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

from fryvo.core import privacy


def test_origin_of_normalizes_default_ports_and_case():
    assert privacy.origin_of("HTTPS://Example.COM:443/path?q=1") == "https://example.com"
    assert privacy.origin_of("http://example.com:80/a") == "http://example.com"
    assert privacy.origin_of("http://example.com:8080/a") == "http://example.com:8080"
    assert privacy.origin_of("https://[::1]:8443/x") == "https://[::1]:8443"
    assert privacy.origin_of("about:blank") is None
    assert privacy.origin_of("data:text/plain,hi") is None
    assert privacy.origin_of(None) is None
    assert privacy.origin_of("http://[broken") is None


def test_cross_origin_detection():
    assert privacy.is_cross_origin(
        "https://news.example/article/1", "https://tracker.example/pixel.js"
    )
    assert not privacy.is_cross_origin(
        "https://news.example/a", "https://news.example/b"
    )
    assert not privacy.is_cross_origin("about:blank", "https://news.example/a")


def test_cookie_filter_blocks_third_party_only():
    class Request:
        def __init__(self, third_party):
            self._third_party = third_party

        def thirdParty(self):
            return self._third_party

    assert privacy.allow_cookie_request(Request(False)) is True
    assert privacy.allow_cookie_request(Request(True)) is False

    class Broken:
        def thirdParty(self):
            raise RuntimeError("gone")

    assert privacy.allow_cookie_request(Broken()) is True


def test_privacy_headers_dnt_gpc_and_referrer():
    headers = privacy.privacy_headers(
        "https://site.example/secret/page?token=1",
        "https://cdn.example/lib.js",
    )
    assert headers["DNT"] == "1"
    assert headers["Sec-GPC"] == "1"
    assert headers["Referer"] == "https://site.example/"

    # Same-origin: Referer не трогаем, чтобы не ломать сайт.
    same = privacy.privacy_headers(
        "https://site.example/a", "https://site.example/b"
    )
    assert "Referer" not in same
    assert same["DNT"] == "1"


def test_private_mode_strips_cross_origin_referrer():
    headers = privacy.privacy_headers(
        "https://site.example/page",
        "https://tracker.example/pixel",
        private=True,
    )
    assert headers["Referer"] == ""
    assert headers["DNT"] == "1"
    assert headers["Sec-GPC"] == "1"
