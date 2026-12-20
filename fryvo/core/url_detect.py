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

"""Распознавание и нормализация URL, введённых в командной строке.

looks_like_url() отличает адрес от обычного текста (который не ищется
автоматически), а normalize_url() дописывает http://, если схема не указана.
"""
import ipaddress
import re

_HAS_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_KNOWN_SCHEME_RE = re.compile(
    r"^(?:about|data|file|javascript|mailto|view-source):", re.IGNORECASE
)
_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")


def looks_like_url(text):
    """True, если строка похожа на адрес, а не на обычный текст."""
    if not isinstance(text, str):
        return False
    text = text.strip()
    if not text or any(ch.isspace() for ch in text):
        return False
    if text.startswith("/"):
        return False
    if _HAS_SCHEME_RE.match(text):
        rest = text.split("://", 1)[1]
        return bool(rest)
    if _KNOWN_SCHEME_RE.match(text):
        return True

    # Отделяем хост от пути, запроса и якоря.
    authority = re.split(r"[/?#]", text, maxsplit=1)[0]
    if not authority:
        return False
    if "@" in authority:
        authority = authority.rsplit("@", 1)[1]

    if authority.startswith("["):
        end = authority.find("]")
        if end == -1:
            return False
        host = authority[1:end]
        tail = authority[end + 1:]
        if tail and not re.fullmatch(r":\d+", tail):
            return False
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            return False
        return True

    if ":" in authority:
        host, _, port = authority.partition(":")
        if not port.isdigit():
            return False
    else:
        host = authority
    if not host:
        return False
    if host.lower() == "localhost":
        return True
    try:
        ipaddress.IPv4Address(host)
        return True
    except ValueError:
        pass

    labels = host.split(".")
    if len(labels) < 2:
        return False
    if any(not _LABEL_RE.match(label) for label in labels):
        return False
    tld = labels[-1]
    return len(tld) >= 2 and any(ch.isalpha() for ch in tld)


def normalize_url(url):
    """Дописывает http://, если у адреса нет схемы."""
    if not isinstance(url, str):
        return url
    url = url.strip()
    if not url:
        return url
    if _HAS_SCHEME_RE.match(url) or _KNOWN_SCHEME_RE.match(url):
        return url
    if url.startswith("//"):
        return "http:" + url
    return "http://" + url
