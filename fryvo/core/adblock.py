# FRYVO Browser Terminal Edition
# Copyright (C) 2026 FRYVONYX
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.

"""Блокировщик рекламы и трекеров для FRYVO.

Фильтрация работает на уровне сетевых запросов QtWebEngine: демон
перехватывает запрос и отвечает block(), поэтому рекламный ресурс не
скачивается и не занимает ОЗУ. Список встроенный (основные рекламные
сети и трекеры), плюс необязательный пользовательский файл
~/.config/fryvo/adblock.txt: по одному домену или пути (/ads/) в строке.
"""
import threading
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit

from fryvo.core.paths import config_dir

DEFAULT_ENABLED = True

# Домены и их поддомены. Достаточно компактный список самых частых
# рекламных/трекерных сетей: он не превращает обычные сайты в белый
# список и не требует загрузки внешних списков.
BLOCKED_DOMAINS = frozenset({
    "2mdn.net",
    "adcolony.com",
    "adform.net",
    "adfox.ru",
    "adfox.yandex.ru",
    "adnxs.com",
    "ads.vk.com",
    "ads.yandex.ru",
    "adservice.google.com",
    "adsrvr.org",
    "advertising.com",
    "agkn.com",
    "amazon-adsystem.com",
    "an.yandex.ru",
    "applovin.com",
    "appnexus.com",
    "bidswitch.net",
    "bluekai.com",
    "casalemedia.com",
    "chartboost.com",
    "contextweb.com",
    "criteo.com",
    "criteo.net",
    "demdex.net",
    "districtm.io",
    "doubleclick.net",
    "doubleverify.com",
    "everesttech.net",
    "exelator.com",
    "flashtalking.com",
    "googleadservices.com",
    "googlesyndication.com",
    "googletagservices.com",
    "iasds01.com",
    "indexexchange.com",
    "inmobi.com",
    "krxd.net",
    "mathtag.com",
    "mc.yandex.ru",
    "moatads.com",
    "mopub.com",
    "omtrdc.net",
    "openx.net",
    "outbrain.com",
    "pubmatic.com",
    "quantcount.com",
    "quantserve.com",
    "rlcdn.com",
    "rubiconproject.com",
    "scorecardresearch.com",
    "serving-sys.com",
    "sharethrough.com",
    "sizmek.com",
    "smartadserver.com",
    "taboola.com",
    "target.my.com",
    "teads.tv",
    "top-fwz1.mail.ru",
    "turn.com",
    "vungle.com",
    "yandexmetrica.com",
    "zedo.com",
})

# Сегменты пути, которые почти всегда означают рекламный ресурс.
BLOCKED_PATH_SEGMENTS = frozenset({
    "adclick",
    "adfox",
    "adserver",
    "adservice",
    "ads",
    "advertisement",
    "advertising",
    "adzone",
    "pagead",
    "popunder",
    "prebid",
})

# Имена рекламных скриптов/кадров, которые встречаются без отдельного
# сегмента пути.
BLOCKED_PATH_FRAGMENTS = (
    "/ad.js",
    "/ad_status.js",
    "/adframe.",
    "/ads.js",
    "/adsbygoogle.js",
    "/advert.js",
    "/advertisement.js",
    "/gpt.js",
)

# Параметры запроса, по которым рекламные сети отдают баннеры.
BLOCKED_QUERY_KEYS = frozenset({
    "ad_slot",
    "ad_unit",
    "ad_type",
    "adserver",
    "adslot",
    "adunit",
    "advertiser",
    "adzone",
})


def user_rules_path():
    """Необязательный пользовательский список: ~/.config/fryvo/adblock.txt."""
    return config_dir() / "adblock.txt"


def _host_matches(host, domains):
    """example.com и любой его поддомен; без ложных срабатываний notexample.com."""
    labels = host.split(".")
    for index in range(len(labels)):
        if ".".join(labels[index:]) in domains:
            return True
    return False


def _load_user_rules(path):
    """Прочитать простой список: домен или путь, по одному в строке.

    Поддерживаются комментарии (#, !), формат hosts (0.0.0.0 domain) и
    Adblock-подобная запись ||domain^ (без сложного синтаксиса).
    """
    domains, fragments = set(), []
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return domains, tuple(fragments)
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!")):
            continue
        if line.startswith("||"):
            line = line[2:]
        line = line.rstrip("^")
        if line.startswith(("0.0.0.0 ", "127.0.0.1 ")):
            line = line.split()[-1]
        line = line.strip().lstrip(".")
        if not line:
            continue
        if line.startswith("/"):
            fragments.append(line.lower())
        elif "/" not in line and " " not in line:
            domains.add(line.lower())
    return domains, tuple(fragments)


class AdBlockRules:
    """Набор правил: встроенные + необязательные пользовательские."""

    def __init__(self, path=None):
        self.path = Path(path) if path else user_rules_path()
        user_domains, user_fragments = _load_user_rules(self.path)
        self.domains = BLOCKED_DOMAINS | user_domains
        self.path_segments = BLOCKED_PATH_SEGMENTS
        self.path_fragments = BLOCKED_PATH_FRAGMENTS + user_fragments

    def rule_count(self):
        return (
            len(self.domains)
            + len(self.path_segments)
            + len(self.path_fragments)
        )

    def matches(self, url):
        try:
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https"):
                return False
            host = (parts.hostname or "").lower().rstrip(".")
        except (TypeError, ValueError):
            return False
        if not host:
            return False
        if _host_matches(host, self.domains):
            return True

        path = (parts.path or "").lower()
        if any(
            segment in self.path_segments
            for segment in path.split("/")
            if segment
        ):
            return True
        if any(fragment in path for fragment in self.path_fragments):
            return True

        query = (parts.query or "").lower()
        if query:
            for pair in query.split("&"):
                key = pair.split("=", 1)[0]
                if key in BLOCKED_QUERY_KEYS:
                    return True
        return False


class AdBlockController:
    """Потокобезопасное состояние блокировщика для сетевого потока Qt."""

    # Ограниченный LRU-кеш результатов matches(): страницы часто запрашивают
    # один и тот же URL повторно, а кеш не растёт бесконечно.
    MATCH_CACHE_SIZE = 512

    def __init__(self, enabled=DEFAULT_ENABLED, path=None, cache_size=None):
        self._lock = threading.Lock()
        self._enabled = bool(enabled)
        self._blocked = 0
        self._rules = AdBlockRules(path)
        self._cache_size = max(1, int(cache_size or self.MATCH_CACHE_SIZE))
        self._match_cache = OrderedDict()

    def should_block(self, url):
        cacheable = isinstance(url, str)
        with self._lock:
            if not self._enabled:
                return False
            rules = self._rules
            if cacheable:
                cached = self._match_cache.get(url)
                if cached is not None:
                    self._match_cache.move_to_end(url)
                    if cached:
                        self._blocked += 1
                    return cached
        matched = bool(rules.matches(url))
        with self._lock:
            if matched:
                self._blocked += 1
            # Если правила перечитали, пока шёл матчинг, не кешируем
            # результат по старым правилам.
            if cacheable and self._rules is rules:
                self._match_cache[url] = matched
                self._match_cache.move_to_end(url)
                while len(self._match_cache) > self._cache_size:
                    self._match_cache.popitem(last=False)
        return matched

    def set_enabled(self, enabled):
        with self._lock:
            self._enabled = bool(enabled)
            return self._enabled

    def status(self):
        with self._lock:
            return {
                "enabled": self._enabled,
                "blocked": self._blocked,
                "rules": self._rules.rule_count(),
            }

    def reload_rules(self):
        rules = AdBlockRules(self._rules.path)
        with self._lock:
            self._rules = rules
            self._match_cache.clear()
            return {
                "enabled": self._enabled,
                "blocked": self._blocked,
                "rules": self._rules.rule_count(),
            }


def enabled_from_config(config):
    """Настройка adblock из config.json; по умолчанию включено."""
    if config is None:
        return DEFAULT_ENABLED
    value = config.data.get("adblock")
    return value if isinstance(value, bool) else DEFAULT_ENABLED
