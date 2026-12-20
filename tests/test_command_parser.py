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
    def __init__(self):
        self.active_session = "main"
        self.private = set()
        self.sessions = ["main"]

    def is_private(self, name):
        return name in self.private


@pytest.fixture
def parser(tmp_path, monkeypatch):
    # изолируем все пути от домашней папки пользователя
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    term = FakeTerm()
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    parser = CommandParser(FakeSessions(), term, config)
    return parser, term


def test_cmd_go_tells_daemon_whether_to_record(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.cmd_go("https://example.com")
    assert calls[-1] == {
        "action": "go",
        "session": "main",
        "url": "https://example.com",
        "record": True,
    }
    assert "Opening browser window" in term.output()

    p.cmd_go("https://example.com", record=False)
    assert calls[-1]["record"] is False

    # CLI больше не пишет историю сам - это делает демон
    assert p.history.data == {}


def test_cmd_go_without_argument(parser):
    p, term = parser
    p.cmd_go("")
    assert "Missing argument" in term.output()


def test_cmd_go_browser_error_is_shown(parser, monkeypatch):
    p, term = parser
    monkeypatch.setattr(
        cp_module, "send_ipc", lambda req, timeout=2.0: {"status": "error", "msg": "boom"}
    )
    p.cmd_go("https://example.com")
    assert "Browser Error: boom" in term.output()


def test_history_go_passes_record_false(parser, monkeypatch):
    p, term = parser
    p.history.record("main", "https://a.example")
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.cmd_history_go("1")
    assert calls[-1]["url"] == "https://a.example"
    assert calls[-1]["record"] is False

    term2 = FakeTerm()
    p.term = term2
    p.cmd_history_go("99")
    assert "No history entry #99" in term2.output()


def test_history_go_validation(parser):
    p, term = parser
    p.cmd_history_go("abc")
    assert "Usage" in term.output()


def test_status_shows_title_and_url(parser, monkeypatch):
    p, term = parser

    def fake_send(request, timeout=2.0):
        if request.get("action") == "get_sessions_info":
            return {
                "status": "ok",
                "sessions": [
                    {
                        "name": "main",
                        "url": "https://example.com",
                        "title": "Example Domain",
                    }
                ],
            }
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.cmd_status()
    out = term.output()
    assert "Workspace: main" in out
    assert "Title:     Example Domain" in out
    assert "URL:       https://example.com" in out


def test_parse_dispatches_vim_chain(parser, monkeypatch):
    p, term = parser
    calls = []
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda req, timeout=2.0: calls.append(req) or {"status": "ok"},
    )
    p.parse("/f2r")
    assert [c["action"] for c in calls] == ["reload", "reload"]


def test_cmd_find_search_and_report(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok", "matches": 7, "active": 2}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse("/F FIND hello world")
    assert calls[-1] == {
        "action": "find",
        "session": "main",
        "text": "hello world",
    }
    assert "Match 2 of 7" in term.output()


def test_cmd_find_next_prev_clear(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok", "matches": 3, "active": 1}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse("/f find next")
    assert calls[-1] == {"action": "find", "session": "main", "next": True}

    p.parse("/F FIND PREV")
    assert calls[-1] == {"action": "find", "session": "main", "prev": True}

    p.parse("/f find clear")
    assert calls[-1] == {"action": "find", "session": "main", "clear": True}
    assert "Find cleared" in term.output()

    # "next steps" - это текст поиска, а не команда NEXT
    p.parse("/F FIND next steps")
    assert calls[-1] == {
        "action": "find",
        "session": "main",
        "text": "next steps",
    }


def test_cmd_find_not_found_and_errors(parser, monkeypatch):
    p, term = parser
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda req, timeout=2.0: {"status": "ok", "matches": 0, "active": 0},
    )
    p.parse("/F FIND zzz")
    assert "Not found" in term.output()

    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda req, timeout=2.0: {"status": "error", "msg": "boom"},
    )
    p.parse("/F FIND qqq")
    assert "Browser Error: boom" in term.output()

    term2 = FakeTerm()
    p.term = term2
    p.parse("/F FIND")
    assert "Usage: /F FIND" in term2.output()


def test_completion_context(parser):
    p, term = parser
    p.sm.sessions = ["main", "study", "secret"]
    p.sm.private.add("secret")
    p.history.record("main", "https://old.example")
    p.history.record("main", "https://new.example")
    ctx = p.completion_context()
    assert ctx["workspaces"] == ["main", "study", "secret"]
    assert ctx["private"] == {"secret"}
    assert "google" in ctx["engines"]
    assert ctx["aliases"]["ddg"] == "duckduckgo"
    assert ctx["history"] == ["https://new.example", "https://old.example"]

    # у приватного пространства истории нет
    p.sm.active_session = "secret"
    assert p.completion_context()["history"] == []
