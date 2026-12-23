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

"""Лёгкие сетевые меры приватности (без лишней памяти и процессов).

Здесь только чистые функции, которые использует демон:
- блокировка сторонних cookies (cookieStore.setCookieFilter);
- заголовки DNT / Sec-GPC;
- сокращение Referer до origin на сторонних запросах, а в приватных
  окнах - полное удаление Referer для cross-origin запросов.

Никаких баз трекеров в памяти и никаких новых фоновых потоков.
"""
from urllib.parse import urlsplit

DNT = ("DNT", "1")
GPC = ("Sec-GPC", "1")


def origin_of(url):
    """http(s) origin в виде scheme://host[:port] или None для мусора."""
    if not isinstance(url, str) or not url:
        return None
    try:
        parts = urlsplit(url)
        scheme = (parts.scheme or "").lower()
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    if scheme not in ("http", "https") or not host:
        return None
    if ":" in host:
        host = f"[{host}]"
    default_port = 80 if scheme == "http" else 443
    if port and port != default_port:
        return f"{scheme}://{host}:{port}"
    return f"{scheme}://{host}"


def is_cross_origin(first_party_url, request_url):
    first = origin_of(first_party_url)
    target = origin_of(request_url)
    return bool(first and target and first != target)


def allow_cookie_request(request):
    """Callback для QWebEngineCookieStore.setCookieFilter.

    True - разрешить cookie. Сторонние (третьесторонние) cookies
    блокируются: это мешает cross-site трекерам, но не ломает вход на
    основном сайте. Если Qt не смог определить thirdParty, разрешаем.
    """
    try:
        return not bool(request.thirdParty())
    except Exception:
        return True


def privacy_headers(first_party_url, request_url, private=False):
    """Заголовки приватности для запроса (DNT, GPC и Referer).

    Для cross-origin запросов Referer урезается до origin сайта (без
    пути и query). В приватном окне он удаляется полностью (пустое
    значение снимает заголовок в QtWebEngine).
    """
    headers = {DNT[0]: DNT[1], GPC[0]: GPC[1]}
    first = origin_of(first_party_url)
    target = origin_of(request_url)
    if first and target and first != target:
        headers["Referer"] = "" if private else first + "/"
    return headers
