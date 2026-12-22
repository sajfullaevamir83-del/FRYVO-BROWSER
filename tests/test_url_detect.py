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

import pytest

from fryvo.core import command_parser as cp_module
from fryvo.core.command_parser import CommandParser
from fryvo.core.config import ConfigStore
from fryvo.core.url_detect import looks_like_url, normalize_url


class FakeTerm:
    def __init__(self):
        self.lines = []

    def print(self, text):
        self.lines.append(text)

    def print_raw(self, text):
        self.lines.append(text)

    def output(self):
        return "\n".join(self.lines)


class FakeSessions:
    active_session = "main"
    private = set()

    def is_private(self, name):
        return name in self.private


@pytest.mark.parametrize(
    "text",
    [
        "example.com",
        "sub.example.co.uk/path?q=1#top",
        "https://example.com",
        "http://localhost:8080/x",
        "ftp://files.example.org",
        "localhost",
        "localhost:3000",
        "127.0.0.1:8000",
        "[::1]:8000",
        "about:blank",
    ],
)
def test_looks_like_url_accepts_addresses(text):
    assert looks_like_url(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "hello",
        "hello world",
        "minecraft",
        "/fs query",
        "/f",
        "example.com extra",
        "foo.",
        ".com",
        "exam..ple.com",
        "1.5",
        "example.c",
        "https://",
        "example.com:notaport",
    ],
)
def test_looks_like_url_rejects_plain_text_and_garbage(text):
    assert not looks_like_url(text)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("example.com", "http://example.com"),
        ("example.com/a?b=1", "http://example.com/a?b=1"),
        ("  example.com  ", "http://example.com"),
        ("https://example.com", "https://example.com"),
        ("HTTP://EXAMPLE.COM", "HTTP://EXAMPLE.COM"),
        ("about:blank", "about:blank"),
        ("localhost:3000", "http://localhost:3000"),
        ("//example.com/x", "http://example.com/x"),
        ("", ""),
    ],
)
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


@pytest.fixture
def parser(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    term = FakeTerm()
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    p = CommandParser(FakeSessions(), term, config)
    return p, term


def test_parse_auto_opens_url(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse("example.com")
    assert calls[-1]["action"] == "go"
    assert calls[-1]["url"] == "http://example.com"
    assert "Opening browser window" in term.output()


def test_parse_plain_text_shows_hint_and_does_not_search(parser, monkeypatch):
    p, term = parser
    calls = []
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda request, timeout=2.0: calls.append(request) or {"status": "ok"},
    )
    p.parse("hello world")
    out = term.output()
    assert "Not a URL or command: hello world" in out
    assert "Search it:  /F SEARCH hello world   or   /FS hello world" in out
    assert "Commands:   /F HELP" in out
    assert "Unknown command or invalid URL" not in out
    assert calls == []


def test_parse_search_mode_still_searches_plain_text(parser, monkeypatch):
    p, term = parser
    calls = []
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda request, timeout=2.0: calls.append(request) or {"status": "ok"},
    )
    p.search_mode = True
    p.parse("hello world")
    assert calls[-1]["action"] == "go"
    assert "hello" in calls[-1]["url"]


def test_parse_search_mode_bare_prefix_leaves_mode(parser):
    p, term = parser
    p.search_mode = True
    p.parse("/f")
    assert p.search_mode is False
    assert "Search mode off." in term.output()


def test_parse_invalid_slash_command_still_uses_prefix_hint(parser):
    p, term = parser
    p.parse("/x something")
    assert "Invalid command prefix" in term.output()


def test_browser_manager_url_to_qurl_normalizes(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager

    assert browser_manager._url_to_qurl("example.com").toString() == "http://example.com"
    assert (
        browser_manager._url_to_qurl("https://example.com/a").toString()
        == "https://example.com/a"
    )
    assert (
        browser_manager._url_to_qurl("about:blank").toString() == "about:blank"
    )
