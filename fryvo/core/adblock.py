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
import contextlib
import json
import os
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit

try:
    import fcntl
except ImportError:  # не Linux - работаем без блокировки
    fcntl = None

from fryvo.core.paths import config_dir, ensure_private_dir, harden_fd

DEFAULT_ENABLED = True
MAX_SUBSCRIPTION_BYTES = 2 * 1024 * 1024
SUBSCRIPTION_TIMEOUT = 10.0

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


def subscriptions_registry_path():
    """Реестр лёгких подписок: ~/.config/fryvo/adblock_subscriptions.json."""
    return config_dir() / "adblock_subscriptions.json"


def subscriptions_dir():
    """Кеш скачанных/скопированных файлов подписок."""
    return config_dir() / "adblock_subs"


def _host_matches(host, domains):
    """example.com и любой его поддомен; без ложных срабатываний notexample.com."""
    labels = host.split(".")
    for index in range(len(labels)):
        if ".".join(labels[index:]) in domains:
            return True
    return False


def _parse_rules_text(text):
    """Разобрать лёгкий формат: домены, пути, hosts, ||domain^ и @@ исключения.

    Возвращает (domains, fragments, exception_domains, exception_fragments).
    Сложный синтаксис (косметические правила ##, опции $, регулярки)
    намеренно не поддерживается: список читается за один проход и почти не
    занимает памяти.
    """
    domains, fragments = set(), []
    exception_domains, exception_fragments = set(), []

    def add_fragment(target, fragment):
        if fragment and fragment not in target:
            target.append(fragment)

    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!", "[")):
            continue
        if "##" in line or "#@#" in line:
            # Косметические правила (скрытие элементов) не поддерживаются.
            continue
        exception = line.startswith("@@")
        if exception:
            line = line[2:].strip()
            if not line:
                continue
        # Опции вроде $third-party/$script отбрасываем.
        if "$" in line:
            line = line.split("$", 1)[0].strip()
        if line.startswith(("0.0.0.0 ", "127.0.0.1 ")):
            parts = line.split()
            line = parts[-1] if len(parts) > 1 else ""
        if line.startswith("||"):
            line = line[2:]
        elif line.startswith("|"):
            line = line[1:]
        line = line.rstrip("^|").strip().lstrip(".")
        if not line:
            continue
        if "/" in line:
            host_part, _, path_part = line.partition("/")
            if host_part and "." in host_part and not host_part.startswith("*"):
                # ||example.com/ads/* -> фрагмент пути /ads/
                fragment = ("/" + path_part).replace("*", "").lower()
                if fragment == "/":
                    continue
            else:
                fragment = line.replace("*", "").lower()
            if exception:
                add_fragment(exception_fragments, fragment)
            else:
                add_fragment(fragments, fragment)
            continue
        host = line.lower().strip("*").strip(".")
        if not host or " " in host or "*" in host:
            continue
        if exception:
            exception_domains.add(host)
        else:
            domains.add(host)
    return domains, tuple(fragments), exception_domains, tuple(exception_fragments)


def _empty_rules():
    return set(), (), set(), ()


def _load_rules_file(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return _empty_rules()
    return _parse_rules_text(text)


def _load_user_rules(path):
    """Прочитать простой список: домен или путь, по одному в строке."""
    domains, fragments, _exc_domains, _exc_fragments = _load_rules_file(path)
    return domains, fragments


def _clean_entry(item):
    if not isinstance(item, dict):
        return None
    name = item.get("name")
    source = item.get("source")
    file = item.get("file")
    if not isinstance(name, str) or not name.strip():
        return None
    if not isinstance(source, str) or not source.strip():
        return None
    if not isinstance(file, str) or not file.strip():
        return None
    updated = item.get("updated")
    size = item.get("bytes")
    return {
        "name": name.strip(),
        "source": source.strip(),
        "file": file.strip(),
        "updated": int(updated) if isinstance(updated, (int, float)) else 0,
        "bytes": int(size) if isinstance(size, (int, float)) else 0,
    }


def load_subscription_files(registry_path=None):
    """Пути кеш-файлов активных подписок из реестра (без сети)."""
    path = Path(registry_path) if registry_path else subscriptions_registry_path()
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    files = []
    seen_names = set()
    for item in raw:
        entry = _clean_entry(item)
        if entry is None or entry["name"] in seen_names:
            continue
        seen_names.add(entry["name"])
        files.append(entry["file"])
    return files


def _slugify(value, fallback="subscription"):
    slug = re.sub(r"[^a-z0-9_-]+", "-", (value or "").lower())
    slug = slug.strip("-_")
    return (slug[:48] or fallback)


def _default_subscription_name(source):
    raw = (source or "").strip()
    if raw.lower().startswith(("http://", "https://")):
        parts = urlsplit(raw)
        candidate = os.path.basename(parts.path.rstrip("/")) or (
            parts.hostname or ""
        )
    else:
        candidate = os.path.basename(os.path.expanduser(raw).rstrip("/"))
    stem = os.path.splitext(candidate)[0]
    return _slugify(stem)


def _fetch_subscription_text(source):
    """Текст подписки из http(s)-URL или локального файла (лимит размера)."""
    raw = (source or "").strip()
    if not raw:
        raise ValueError("empty subscription source")
    if raw.lower().startswith(("http://", "https://")):
        from urllib.request import Request, urlopen

        request = Request(
            raw,
            headers={"User-Agent": "FRYVO-Browser/1.8 (lightweight adblock)"},
        )
        with urlopen(request, timeout=SUBSCRIPTION_TIMEOUT) as response:
            data = response.read(MAX_SUBSCRIPTION_BYTES + 1)
        if len(data) > MAX_SUBSCRIPTION_BYTES:
            raise ValueError(
                f"subscription is larger than {MAX_SUBSCRIPTION_BYTES} bytes"
            )
        return data.decode("utf-8", "replace")
    path = Path(os.path.expanduser(raw))
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise OSError(f"cannot read {path}: {exc}") from exc
    if size > MAX_SUBSCRIPTION_BYTES:
        raise ValueError(
            f"subscription is larger than {MAX_SUBSCRIPTION_BYTES} bytes"
        )
    return path.read_text(encoding="utf-8", errors="replace")


class SubscriptionStore:
    """Лёгкие подписки: реестр в JSON и локальный кеш файлов правил.

    Сеть используется только CLI во время add/update; демон читает лишь
    локальные кеш-файлы и никогда не ходит в интернет сам.
    """

    def __init__(self, registry_path=None, cache_dir=None):
        self.registry_path = (
            Path(registry_path)
            if registry_path
            else subscriptions_registry_path()
        )
        self.lock_path = self.registry_path.with_name(
            self.registry_path.name + ".lock"
        )
        if cache_dir is not None:
            self.cache_dir = Path(cache_dir)
        elif registry_path is not None:
            self.cache_dir = self.registry_path.with_name("adblock_subs")
        else:
            self.cache_dir = subscriptions_dir()

    @contextlib.contextmanager
    def _locked(self):
        if fcntl is None:
            yield
            return
        ensure_private_dir(self.registry_path.parent)
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        harden_fd(fd, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def _load(self):
        try:
            with open(self.registry_path, encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []
        entries, seen = [], set()
        for item in raw:
            entry = _clean_entry(item)
            if entry is None or entry["name"] in seen:
                continue
            seen.add(entry["name"])
            entries.append(entry)
        return entries

    def _write_registry(self, entries):
        ensure_private_dir(self.registry_path.parent)
        tmp = self.registry_path.with_name(self.registry_path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        harden_fd(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.registry_path)

    def _write_cache_file(self, path, text):
        ensure_private_dir(path.parent)
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        harden_fd(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)

    def entries(self):
        with self._locked():
            return self._load()

    def get(self, name):
        wanted = _slugify(name) if name else ""
        for entry in self.entries():
            if entry["name"] == wanted or entry["name"] == (name or "").strip():
                return entry
        return None

    def add(self, source, name=None):
        source = (source or "").strip()
        if not source:
            raise ValueError("subscription source is required")
        text = _fetch_subscription_text(source)
        with self._locked():
            entries = self._load()
            names = {entry["name"] for entry in entries}
            if name and str(name).strip():
                slug = _slugify(str(name).strip())
                if slug in names:
                    raise ValueError(f"subscription '{slug}' already exists")
            else:
                base = _default_subscription_name(source)
                slug = base
                counter = 2
                while slug in names:
                    slug = f"{base}-{counter}"
                    counter += 1
            cache_file = self.cache_dir / f"{slug}.txt"
            self._write_cache_file(cache_file, text)
            entry = {
                "name": slug,
                "source": source,
                "file": str(cache_file),
                "updated": int(time.time()),
                "bytes": len(text.encode("utf-8")),
            }
            entries.append(entry)
            try:
                self._write_registry(entries)
            except OSError:
                try:
                    cache_file.unlink()
                except OSError:
                    pass
                raise
        return entry

    def update(self, name=None):
        results = []
        with self._locked():
            entries = self._load()
            if name is not None:
                wanted = (name or "").strip()
                targets = [
                    entry for entry in entries
                    if entry["name"] == wanted or entry["name"] == _slugify(wanted)
                ]
                if not targets:
                    raise ValueError(f"no subscription '{wanted}'")
            else:
                targets = list(entries)
            for entry in targets:
                try:
                    text = _fetch_subscription_text(entry["source"])
                    self._write_cache_file(Path(entry["file"]), text)
                    entry["updated"] = int(time.time())
                    entry["bytes"] = len(text.encode("utf-8"))
                    results.append((entry["name"], True, None))
                except (OSError, ValueError) as exc:
                    results.append((entry["name"], False, str(exc)))
            self._write_registry(entries)
        return results

    def remove(self, name):
        wanted = (name or "").strip()
        with self._locked():
            entries = self._load()
            target = None
            for entry in entries:
                if entry["name"] == wanted or entry["name"] == _slugify(wanted):
                    target = entry
                    break
            if target is None:
                return None
            entries = [entry for entry in entries if entry is not target]
            self._write_registry(entries)
            try:
                Path(target["file"]).unlink()
            except OSError:
                pass
        return target


def count_rules_file(path):
    """Сколько правил (домены, пути, исключения) в файле подписки."""
    domains, fragments, exc_domains, exc_fragments = _load_rules_file(path)
    return len(domains) + len(fragments) + len(exc_domains) + len(exc_fragments)


class AdBlockRules:
    """Набор правил: встроенные + adblock.txt + лёгкие подписки."""

    def __init__(self, path=None, subscription_files=None, registry_path=None):
        self.path = Path(path) if path else user_rules_path()
        # При явном path без registry_path подписки не подмешиваются:
        # так тесты и отдельные экземпляры правил остаются изолированными.
        if subscription_files is None:
            if registry_path is not None or path is None:
                subscription_files = load_subscription_files(registry_path)
            else:
                subscription_files = []
        seen = set()
        self.subscription_files = []
        for item in subscription_files or []:
            if not item:
                continue
            candidate = str(item)
            if candidate in seen:
                continue
            seen.add(candidate)
            self.subscription_files.append(candidate)

        domains = set(BLOCKED_DOMAINS)
        fragments = list(BLOCKED_PATH_FRAGMENTS)
        exception_domains = set()
        exception_fragments = []

        sources = [str(self.path)] + self.subscription_files
        seen_sources = set()
        for source in sources:
            if source in seen_sources:
                continue
            seen_sources.add(source)
            extra_domains, extra_fragments, extra_exc_domains, extra_exc_fragments = (
                _load_rules_file(source)
            )
            domains |= extra_domains
            exception_domains |= extra_exc_domains
            for fragment in extra_fragments:
                if fragment not in fragments:
                    fragments.append(fragment)
            for fragment in extra_exc_fragments:
                if fragment not in exception_fragments:
                    exception_fragments.append(fragment)

        self.domains = frozenset(domains)
        self.path_segments = BLOCKED_PATH_SEGMENTS
        self.path_fragments = tuple(fragments)
        self.exception_domains = frozenset(exception_domains)
        self.exception_fragments = tuple(exception_fragments)

    def rule_count(self):
        return (
            len(self.domains)
            + len(self.path_segments)
            + len(self.path_fragments)
            + len(self.exception_domains)
            + len(self.exception_fragments)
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
        path = (parts.path or "").lower()
        # Исключения @@ важнее любых блокирующих правил (включая встроенные).
        if _host_matches(host, self.exception_domains):
            return False
        if any(fragment in path for fragment in self.exception_fragments):
            return False
        if _host_matches(host, self.domains):
            return True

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

    def __init__(
        self,
        enabled=DEFAULT_ENABLED,
        path=None,
        cache_size=None,
        registry_path=None,
    ):
        self._lock = threading.Lock()
        self._enabled = bool(enabled)
        self._blocked = 0
        self._path = path
        self._registry_path = registry_path
        self._rules = AdBlockRules(path, registry_path=registry_path)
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
                "subscriptions": len(
                    getattr(self._rules, "subscription_files", ())
                ),
            }

    def reload_rules(self):
        rules = AdBlockRules(self._path, registry_path=self._registry_path)
        with self._lock:
            self._rules = rules
            self._match_cache.clear()
            return {
                "enabled": self._enabled,
                "blocked": self._blocked,
                "rules": self._rules.rule_count(),
                "subscriptions": len(self._rules.subscription_files),
            }


def enabled_from_config(config):
    """Настройка adblock из config.json; по умолчанию включено."""
    if config is None:
        return DEFAULT_ENABLED
    value = config.data.get("adblock")
    return value if isinstance(value, bool) else DEFAULT_ENABLED
