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

import json

import pytest

from fryvo.core import command_parser as cp_module
from fryvo.core.command_parser import CommandParser
from fryvo.core.config import ConfigStore


class FakeTerm:
    def __init__(self, confirm_answer=True):
        self.lines = []
        self.confirm_answer = confirm_answer
        self.confirm_questions = []

    def print(self, text):
        self.lines.append(text)

    def print_raw(self, text):
        self.lines.append(text)

    def confirm(self, question):
        self.confirm_questions.append(question)
        answer = self.confirm_answer
        if callable(answer):
            return bool(answer(question))
        return bool(answer)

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
        "private": False,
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
                        "zoom": 125,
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
    assert "Zoom:      125%" in out


def test_status_shows_load_error(parser, monkeypatch):
    p, term = parser

    def fake_send(request, timeout=2.0):
        return {
            "status": "ok",
            "sessions": [
                {
                    "name": "main",
                    "url": "https://bad.example",
                    "title": "",
                    "zoom": 100,
                    "error": "https://bad.example",
                }
            ],
        }

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.cmd_status()
    assert "Error:     failed to load https://bad.example" in term.output()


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


def test_stop_and_hard_reload_commands(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse("/ft")
    assert calls[-1] == {"action": "stop", "session": "main"}
    assert "Stopped loading." in term.output()

    p.parse("/f reload hard")
    assert calls[-1] == {"action": "hard_reload", "session": "main"}
    assert "Reloaded page (cache bypassed)." in term.output()

    p.parse("/F HARDReload")
    assert calls[-1]["action"] == "hard_reload"

    p.parse("/fr")
    assert calls[-1] == {"action": "reload", "session": "main"}
    assert "Reloaded page." in term.output()

    before = len(calls)
    p.parse("/f reload nonsense")
    assert len(calls) == before
    assert "Usage: /F RELOAD [HARD]" in term.output()

    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda req, timeout=2.0: {"status": "error", "msg": "boom"},
    )
    p.parse("/f stop")
    assert "Browser Error: boom" in term.output()


def test_help_mentions_stop_and_hard_reload(parser):
    p, term = parser
    p.parse("/f help")
    out = term.output()
    assert "/f stop[t]" in out
    assert "/f reload hard" in out
    assert "/f hardreload[u]" in out
    assert "Ctrl+Shift+R" in out
    assert "How it works:" in out


def test_mute_commands(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok", "muted": request.get("mode") != "off"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse("/fm on")
    assert calls[-1] == {"action": "mute", "session": "main", "mode": "on"}
    assert "Audio muted." in term.output()

    p.parse("/f mute off")
    assert calls[-1] == {"action": "mute", "session": "main", "mode": "off"}
    assert "Audio unmuted." in term.output()

    p.parse("/fm")
    assert calls[-1] == {"action": "mute", "session": "main", "mode": "toggle"}

    p.parse("/F MUTE")
    assert calls[-1]["mode"] == "toggle"

    term.lines.clear()
    p.parse("/fm maybe")
    assert "Usage: /F MUTE [ON|OFF|TOGGLE]" in term.output()
    assert len(calls) == 4

    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda req, timeout=2.0: {"status": "error", "msg": "boom"},
    )
    p.parse("/fm on")
    assert "Browser Error: boom" in term.output()


def test_status_shows_muted_only_when_muted(parser, monkeypatch):
    p, term = parser

    def fake_send(request, timeout=2.0):
        return {
            "status": "ok",
            "sessions": [
                {
                    "name": "main",
                    "url": "https://example.com",
                    "title": "Example",
                    "zoom": 100,
                    "muted": True,
                }
            ],
        }

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.cmd_status()
    assert "Audio:     muted" in term.output()

    term.lines.clear()

    def fake_unmuted(request, timeout=2.0):
        return {
            "status": "ok",
            "sessions": [{"name": "main", "url": "https://example.com"}],
        }

    monkeypatch.setattr(cp_module, "send_ipc", fake_unmuted)
    p.cmd_status()
    assert "Audio:" not in term.output()


def test_help_mentions_mute(parser):
    p, term = parser
    p.parse("/f help")
    out = term.output()
    assert "/f mute[m] [on|off|toggle]" in out
    assert "Ctrl+M" in out
    assert "audioMuted" in out


def test_short_commands_find_zoom_hardreload(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        action = request.get("action")
        if action == "find":
            return {"status": "ok", "matches": 2, "active": 1}
        if action == "zoom":
            mode = request.get("mode")
            if mode == "in":
                return {"status": "ok", "percent": 110, "factor": 1.1}
            return {"status": "ok", "percent": 150, "factor": 1.5}
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)

    p.parse("/fn hello world")
    assert calls[-1] == {"action": "find", "session": "main", "text": "hello world"}
    assert "Match 1 of 2" in term.output()

    p.parse("/fn next")
    assert calls[-1] == {"action": "find", "session": "main", "next": True}

    p.parse("/fz in")
    assert calls[-1] == {"action": "zoom", "session": "main", "mode": "in"}
    assert "Zoom: 110%" in term.output()

    p.parse("/fz 150")
    assert calls[-1] == {
        "action": "zoom",
        "session": "main",
        "mode": "percent",
        "percent": 150.0,
    }
    assert "Zoom: 150%" in term.output()

    p.parse("/fu")
    assert calls[-1] == {"action": "hard_reload", "session": "main"}
    assert "Reloaded page (cache bypassed)." in term.output()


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


def test_cmd_zoom_commands(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        mode = request.get("mode")
        assert "percent" not in request or mode == "percent"
        if mode == "in":
            percent = 110
        elif mode == "out":
            percent = 90
        elif mode == "reset":
            percent = 100
        else:
            percent = round(request["percent"])
        return {"status": "ok", "percent": percent, "factor": percent / 100}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)

    p.parse("/F ZOOM IN")
    assert calls[-1] == {"action": "zoom", "session": "main", "mode": "in"}
    assert "Zoom: 110%" in term.output()

    p.parse("/f zoom out")
    assert calls[-1] == {"action": "zoom", "session": "main", "mode": "out"}
    assert "Zoom: 90%" in term.output()

    p.parse("/F ZOOM RESET")
    assert calls[-1] == {"action": "zoom", "session": "main", "mode": "reset"}
    assert "Zoom: 100%" in term.output()

    p.parse("/f zoom 150")
    assert calls[-1] == {
        "action": "zoom",
        "session": "main",
        "mode": "percent",
        "percent": 150.0,
    }
    assert "Zoom: 150%" in term.output()

    p.parse("/f zoom 125%")
    assert calls[-1]["percent"] == 125.0
    assert "Zoom: 125%" in term.output()


def test_cmd_zoom_errors(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "error", "msg": "boom"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse("/F ZOOM")
    assert "Usage: /F ZOOM" in term.output()
    p.parse("/F ZOOM abc")
    assert "Usage: /F ZOOM" in term.output()
    term.lines.clear()
    p.parse("/F ZOOM inf")
    assert "Usage: /F ZOOM" in term.output()
    term.lines.clear()
    p.parse("/F ZOOM nan")
    assert "Usage: /F ZOOM" in term.output()
    assert calls == []

    p.parse("/F ZOOM IN")
    assert calls[-1]["mode"] == "in"
    assert "Browser Error: boom" in term.output()


def test_bookmark_commands_and_go(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse("/f bookmark add example.com Example Site")
    assert "Added bookmark #1: Example Site — http://example.com" in term.output()
    p.parse("/fkl")
    assert "Bookmarks (1):" in term.output()
    assert "Example Site — http://example.com" in term.output()
    p.parse("/fka https://ya.ru")
    assert "Added bookmark #2: https://ya.ru" in term.output()

    # Контекст Tab-дополнения содержит закладки
    ctx = p.completion_context()
    assert ctx["bookmarks"] == [
        {"url": "http://example.com", "title": "Example Site"},
        {"url": "https://ya.ru", "title": ""},
    ]

    p.parse("/fkg 1")
    assert calls[-1] == {
        "action": "go",
        "session": "main",
        "url": "http://example.com",
        "record": True,
        "private": False,
    }

    term.lines.clear()
    p.parse("/fkg 99")
    assert "No bookmark #99." in term.output()

    term.lines.clear()
    p.parse("/fkd 1")
    assert "Deleted bookmark #1: Example Site — http://example.com" in term.output()

    p.parse("/f bookmark go abc")
    assert "Usage: /F BOOKMARK GO <number>" in term.output()
    p.parse("/f bookmark del abc")
    assert "Usage: /F BOOKMARK DEL <number>" in term.output()
    p.parse("/f bookmark add")
    assert "Usage: /F BOOKMARK ADD <url> [title]" in term.output()

    p.parse("/fkc")
    assert "Cleared all bookmarks." in term.output()
    assert p.bookmarks.entries() == []


def test_history_find_and_bookmark_rename_via_parser(parser):
    p, term = parser
    p.history.record("main", "https://alpha.example/start")
    p.history.record("main", "https://beta.example")
    p.history.record("main", "https://gamma.example/alpha")
    p.history.record("work", "https://alpha.example/work")

    p.parse("/fyf alpha")
    out = term.output()
    assert "History matches for 'alpha'" in out
    assert "  3  https://gamma.example/alpha" in out
    assert "  1  https://alpha.example/start" in out
    assert "https://beta.example" not in out

    term.lines.clear()
    p.parse("/f history find --all alpha")
    out = term.output()
    assert "across all workspaces (3" in out
    assert "[work] #1" in out
    assert "https://alpha.example/work" in out

    term.lines.clear()
    p.parse("/fyf missing")
    assert "No history matches 'missing'" in term.output()
    p.parse("/f history find")
    assert "Usage: /F HISTORY FIND" in term.output()
    p.parse("/fyf --all")
    assert "Usage: /F HISTORY FIND" in term.output()

    # Приватное пространство истории не имеет.
    p.sm.private.add("secret")
    p.sm.active_session = "secret"
    term.lines.clear()
    p.parse("/fyf alpha")
    assert "Private workspaces keep no history." in term.output()
    p.sm.active_session = "main"

    term.lines.clear()
    p.parse("/fka example.com Old Title")
    p.parse("/fkr 1 New Title")
    assert "Renamed bookmark #1: New Title — http://example.com" in term.output()
    assert p.bookmarks.entries()[0]["title"] == "New Title"
    term.lines.clear()
    p.parse("/f bookmark rename 1")
    assert "Usage: /F BOOKMARK RENAME <number> <title>" in term.output()
    p.parse("/f bookmark rename abc Title")
    assert "Usage: /F BOOKMARK RENAME <number> <title>" in term.output()
    p.parse("/f bookmark rename 99 Title")
    assert "No bookmark #99." in term.output()


def test_bookmark_add_invalid_url_via_parser(parser):
    p, term = parser
    p.parse("/fka not a url")
    assert "Error: not a valid URL." in term.output()


def test_bookmark_export_import_via_parser(parser, tmp_path, monkeypatch):
    p, term = parser
    # путь по умолчанию (~) не должен уходить в настоящую домашнюю папку
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    p.parse("/fka example.com Example")

    # экспорт по умолчанию и в указанный файл
    p.parse("/fkx")
    assert "Exported 1 bookmark(s) to" in term.output()
    assert "fryvo-bookmarks.json" in term.output()

    out = tmp_path / "exported.json"
    term.lines.clear()
    p.parse(f"/fkx {out}")
    assert f"Exported 1 bookmark(s) to {out}" in term.output()
    assert json.loads(out.read_text(encoding="utf-8")) == [
        {"url": "http://example.com", "title": "Example"}
    ]

    # импорт в чистое хранилище (второй "компьютер")
    p.parse("/fkc")
    term.lines.clear()
    p.parse(f"/fki {out}")
    assert "1 added, 0 updated" in term.output()
    assert p.bookmarks.entries() == [
        {"url": "http://example.com", "title": "Example"}
    ]

    # ошибки: нет файла, нет аргумента
    term.lines.clear()
    p.parse(f"/fki {tmp_path / 'missing.json'}")
    assert "Error: file not found:" in term.output()
    p.parse("/f bookmark import")
    assert "Usage: /F BOOKMARK IMPORT <file>" in term.output()
    p.parse("/f bookmark export")
    assert "Exported" in term.output()  # без аргумента - путь по умолчанию


def test_download_list_via_parser(parser, monkeypatch):
    p, term = parser

    # пустой список
    p.parse("/fdl")
    assert term.output() == "No downloads."

    # демон записал скачивание - список его показывает
    p.downloads.record("https://example.com/file.zip", "/tmp/file.zip")
    p.downloads.update("/tmp/file.zip", "completed")
    term.lines.clear()
    p.parse("/f download list")
    out = term.output()
    assert "1 total, newest first" in out
    assert "/tmp/file.zip" in out
    assert "https://example.com/file.zip" in out
    assert "✓" in out

    # без подкоманды - подсказка
    term.lines.clear()
    p.parse("/f download")
    assert "Usage: /F DOWNLOAD LIST [all]" in term.output()

    # подкоманда all передаётся в список
    term.lines.clear()
    p.parse("/fdl all")
    assert "1 total" in term.output()


def test_help_mentions_downloads(parser):
    p, term = parser
    p.parse("/f help")
    out = term.output()
    assert "\nDOWNLOADS\n" in f"\n{out}\n"
    assert "/f download[d] list[l] [all]" in out


def test_help_mentions_bookmark_transfer(parser):
    p, term = parser
    p.parse("/f help")
    out = term.output()
    assert "/f bookmark[k] export[x] [file]" in out
    assert "/f bookmark[k] import[i] <file>" in out


def test_help_mentions_zoom_mute_persistence(parser):
    p, term = parser
    p.parse("/f help")
    out = term.output()
    # масштаб и звук переживают перезапуск - это описано в справке
    assert "saved to disk and restored on the next" in out
    assert "mute state of each workspace is saved" in out


def test_adblock_command_persists_and_calls_ipc(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        if request.get("action") == "adblock_status":
            return {
                "status": "ok",
                "enabled": False,
                "blocked": 7,
                "rules": 42,
            }
        if request.get("action") == "adblock_reload":
            return {"status": "ok", "enabled": True, "blocked": 7, "rules": 43}
        return {
            "status": "ok",
            "enabled": request.get("enabled"),
            "blocked": 7,
            "rules": 42,
        }

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse("/fa off")
    assert calls[-1] == {"action": "adblock", "enabled": False}
    assert p.config.data["adblock"] is False
    assert "Ad blocking disabled" in term.output()

    term.lines.clear()
    p.parse("/f adblock on")
    assert calls[-1] == {"action": "adblock", "enabled": True}
    assert p.config.data["adblock"] is True
    assert "Ad blocking enabled" in term.output()

    term.lines.clear()
    p.parse("/fa status")
    assert calls[-1] == {"action": "adblock_status"}
    out = term.output()
    assert "Ad blocking: off" in out
    assert "Blocked this session: 7" in out
    assert "Rules: 42" in out
    assert "adblock.txt" in out

    term.lines.clear()
    p.parse("/fa reload")
    assert calls[-1] == {"action": "adblock_reload"}
    assert "Ad block rules reloaded: 43 rule(s)." in term.output()

    term.lines.clear()
    p.parse("/fa bogus")
    assert "Usage: /F ADBLOCK" in term.output()


def test_adblock_saves_setting_when_daemon_is_down(parser, monkeypatch):
    p, term = parser
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda request, timeout=2.0: {"status": "error", "msg": "no daemon"},
    )
    p.parse("/fa off")
    assert p.config.data["adblock"] is False
    assert "daemon is not running" in term.output()


def test_ram_command_and_prompt_indicator(parser):
    p, term = parser
    p.memory.snapshot = lambda force=False: {
        "running": True,
        "used": 300 * 1024**2,
        "process_count": 4,
        "system_total": 8 * 1024**3,
        "system_available": 4 * 1024**3,
    }
    p.config.data["ram_indicator"] = True

    p.parse("/f ram")
    out = term.output()
    assert "FRYVO RAM: 300.0 MB in 4 process(es)" in out
    assert "System: 4.0 GB available of 8.0 GB" in out
    assert "Prompt indicator: on" in out

    prompt = "".join(text for _style, text in p.prompt_parts())
    assert "RAM 300.0M" in prompt

    term.lines.clear()
    p.parse("/f ram off")
    assert p.config.data["ram_indicator"] is False
    assert "RAM indicator off." in term.output()
    prompt = "".join(text for _style, text in p.prompt_parts())
    assert "RAM " not in prompt

    term.lines.clear()
    p.parse("/f memory on")
    assert p.config.data["ram_indicator"] is True
    assert "RAM indicator on." in term.output()

    term.lines.clear()
    p.parse("/f ram bogus")
    assert "Usage: /F RAM" in term.output()


def test_status_shows_ram_and_adblock(parser, monkeypatch):
    p, term = parser
    p.memory.snapshot = lambda force=False: {
        "running": True,
        "used": 300 * 1024**2,
        "process_count": 4,
        "system_total": 8 * 1024**3,
        "system_available": 4 * 1024**3,
    }
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda request, timeout=2.0: {
            "status": "ok",
            "sessions": [
                {
                    "name": "main",
                    "url": "https://example.com",
                    "title": "Example",
                    "zoom": 100,
                    "muted": False,
                    "error": "",
                }
            ],
            "adblock": {"enabled": True, "blocked": 9, "rules": 42},
        },
    )
    p.cmd_status()
    out = term.output()
    assert "RAM:       300.0 MB (4 proc)" in out
    assert "System:    4.0 GB free of 8.0 GB" in out
    assert "Ad block:  on (9 blocked)" in out


def test_status_shows_sleeping_and_not_open_window(parser, monkeypatch):
    p, term = parser
    p.memory.snapshot = lambda force=False: {"running": False}

    state = {"sessions": []}

    def fake_send(request, timeout=2.0):
        assert request["action"] == "get_sessions_info"
        return {"status": "ok", "sessions": list(state["sessions"])}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)

    state["sessions"] = [
        {
            "name": "main",
            "url": "https://example.com",
            "title": "Example",
            "zoom": 100,
            "muted": False,
            "error": "",
            "has_window": True,
            "sleeping": True,
        }
    ]
    p.cmd_status()
    assert "Window:    sleeping (page discarded)" in term.output()

    term.lines.clear()
    state["sessions"] = []
    p.cmd_status()
    assert "Window:    not open" in term.output()


def test_help_headings_caps_commands_lowercase_and_how_it_works(parser):
    p, term = parser
    p.parse("/f help")
    out = term.output()
    assert "Tab" in out
    # Заголовки разделов — капсом, команды — строчными.
    for heading in (
        "FRYVO COMMANDS",
        "COMMAND SYNTAX",
        "NAVIGATION",
        "SEARCH MODE",
        "FIND ON PAGE",
        "ZOOM",
        "AUDIO",
        "SEARCH ENGINES",
        "HISTORY",
        "BOOKMARKS",
        "DOWNLOADS",
        "WORKSPACES",
        "PROFILE",
        "AD BLOCKING",
        "MEMORY",
        "SYSTEM",
    ):
        assert f"\n{heading}\n" in f"\n{out}\n", heading
    assert "/F " not in out
    assert "/f find[n] <text>" in out
    assert "/f find[n] next" in out
    assert "/f find[n] prev" in out
    assert "/f find[n] clear" in out
    assert "/f zoom[z] in" in out
    assert "/f zoom[z] out" in out
    assert "/f zoom[z] reset" in out
    assert "/f zoom[z] <percent>" in out
    assert "/f bookmark[k] add[a] <url> [title]" in out
    assert "/f bookmark[k] go[g] <number>" in out
    assert "/f workspace[w] create[c] <name> [private]" in out
    assert "/f adblock[a] [on|off|status|reload]" in out
    assert "/f ram [on|off|status]" in out
    assert "How it works:" in out
    # У каждой команды и раздела описан принцип работы.
    assert out.count("How it works:") >= 10


def test_help_highlights_lowercase_commands(monkeypatch):
    from fryvo.core import colors

    monkeypatch.setattr(colors, "ENABLED", True)
    text = "SYSTEM\n  /f go[g] <url>  open a page\n  /fryvo help\n"
    out = colors.highlight_help(text)
    assert colors.paint("SYSTEM", "yellow") in out
    assert colors.paint("/f", "green") in out
    assert colors.paint("[g]", "green") in out
    assert colors.paint("<url>", "cyan") in out
    assert colors.paint("/fryvo", "green") in out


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


def test_history_go_rejects_negative_and_malformed_numbers(parser):
    p, term = parser
    for bad in ("--3", "-3", "++3", "1.5"):
        term.lines.clear()
        p.cmd_history_go(bad)
        assert "Usage: /F HISTORY GO <number>" in term.output(), bad


def test_history_clear_checks_fresh_disk_data(parser):
    p, term = parser
    # Другой процесс (или демон) записал историю для закрытого пространства
    # уже после создания парсера: /fyc <name> должен увидеть свежий файл.
    p.history.record("old", "https://old.example")
    p.sm.sessions = ["main"]
    p.parse("/fyc old")
    assert "Cleared history for workspace 'old'." in term.output()
    assert p.history.load_data().get("old") == []


def test_huge_numeric_arguments_do_not_crash_parser(parser):
    p, term = parser
    huge = "9" * 5000
    for cmd in (
        f"/fyg {huge}",
        f"/fyd {huge}",
        f"/fkg {huge}",
        f"/fkd {huge}",
        "/f" + huge + "b",
    ):
        term.lines.clear()
        p.parse(cmd)
        assert term.output(), cmd


def test_lowram_command_sets_config_and_reports_status(parser, monkeypatch):
    p, term = parser
    monkeypatch.delenv("FRYVO_LOW_RAM", raising=False)
    monkeypatch.setattr(
        "fryvo.core.lowram.memory.system_memory",
        lambda: {"system_total": 8 * 1024**3, "system_available": 4 * 1024**3},
    )
    p.cmd_lowram("on")
    assert p.config.data["low_ram"] is True
    assert "configured: on" in term.output()
    assert "effective now: on" in term.output()

    term.lines.clear()
    p.cmd_lowram("off")
    assert p.config.data["low_ram"] is False
    term.lines.clear()
    p.cmd_lowram("auto")
    assert p.config.data["low_ram"] == "auto"

    term.lines.clear()
    p.cmd_lowram("status")
    assert "Low-RAM mode:" in term.output()
    assert "auto <=" in term.output()

    term.lines.clear()
    p.cmd_lowram("bogus")
    assert "Usage" in term.output()


def test_status_and_ram_show_low_ram_line(parser, monkeypatch):
    p, term = parser
    class FakeMemory:
        def snapshot(self, force=False):
            return {"running": True, "used": 1024, "process_count": 1}

    p.memory = FakeMemory()
    p.cmd_ram("status")
    assert "Low-RAM mode:" in term.output()

    term.lines.clear()
    p.cmd_status()
    assert "Low-RAM:" in term.output()


def test_play_command_launches_external_player(parser, monkeypatch):
    p, term = parser
    calls = []
    from fryvo.core import player

    monkeypatch.setattr(
        player, "launch", lambda url, quality: calls.append((url, quality))
    )
    p.parse("/f play 720 youtube.com/watch?v=abc")
    assert calls == [("http://youtube.com/watch?v=abc", "720")]
    assert "Playing in mpv (720p)" in term.output()

    term.lines.clear()
    p.cmd_play("not a url")
    assert "Usage: /F PLAY" in term.output()


def test_play_command_reports_missing_tools(parser, monkeypatch):
    p, term = parser
    from fryvo.core import player

    def boom(url, quality):
        raise player.PlayerError("Missing mpv, yt-dlp")

    monkeypatch.setattr(player, "launch", boom)
    p.cmd_play("https://youtu.be/abc")
    assert "Player Error: Missing mpv, yt-dlp" in term.output()


def test_destructive_commands_ask_confirmation_and_cancel(parser, monkeypatch):
    p, term = parser
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)

    # /fp logout: подтверждение с предупреждением, отмена не шлёт IPC.
    term.confirm_answer = False
    p.parse("/f profile logout")
    assert "Cancelled." in term.output()
    assert calls == []
    assert "Warning:" in term.confirm_questions[-1]
    assert "clear cookies" in term.confirm_questions[-1]

    term.lines.clear()
    term.confirm_answer = True
    p.parse("/f profile logout")
    assert calls[-1] == {"action": "clear_logins"}
    assert "Signed out of all sites" in term.output()

    # /fkc: отмена сохраняет закладки, подтверждение удаляет.
    p.bookmarks.add("example.com", "Example", term)
    term.lines.clear()
    term.confirm_answer = False
    p.parse("/fkc")
    assert "Cancelled." in term.output()
    assert len(p.bookmarks.entries()) == 1
    term.lines.clear()
    term.confirm_answer = True
    p.parse("/fkc")
    assert p.bookmarks.entries() == []

    # /fyc: отмена не стирает историю.
    p.history.record("main", "https://a.example")
    term.lines.clear()
    term.confirm_answer = False
    p.parse("/fyc")
    assert "Cancelled." in term.output()
    assert p.history.load_data()["main"] == ["https://a.example"]
    term.lines.clear()
    term.confirm_answer = True
    p.parse("/fyc")
    assert p.history.load_data()["main"] == []

    # /fed: удаление движка тоже требует подтверждения.
    term.lines.clear()
    term.confirm_answer = False
    p.parse("/fed bing")
    assert "Cancelled." in term.output()
    assert "bing" in p.engines.engines
    term.lines.clear()
    term.confirm_answer = True
    p.parse("/fed bing")
    assert "Removed search engine: bing" in term.output()
    assert "bing" not in p.engines.engines


def test_workspace_close_confirms_and_sleep_routes_without_delete(parser):
    p, term = parser
    p.sm.sessions = ["main", "work"]
    p.sm.private = set()
    calls = []
    p.sm.close = lambda name, term: calls.append(("close", name))
    p.sm.sleep = lambda name, term: calls.append(("sleep", name))

    term.confirm_answer = False
    p.parse("/fwd work")
    assert calls == []
    assert "Cancelled." in term.output()
    assert "Warning:" in term.confirm_questions[-1]
    assert "/f workspace sleep" in term.confirm_questions[-1]

    term.lines.clear()
    term.confirm_answer = True
    p.parse("/f workspace close work")
    assert calls == [("close", "work")]

    term.lines.clear()
    p.parse("/fws work")
    assert calls[-1] == ("sleep", "work")
    assert "workspace sleep" not in term.output()  # это не подсказка про удаление

    # Неизвестное имя не должно спрашивать подтверждение удаления.
    before = len(term.confirm_questions)
    term.lines.clear()
    p.parse("/fwd nope")
    assert len(term.confirm_questions) == before


def test_adblock_subscriptions_via_parser(parser, tmp_path, monkeypatch):
    p, term = parser
    calls = []
    source = tmp_path / "list.txt"
    source.write_text("sub-ads.example\n", encoding="utf-8")

    def fake_send(request, timeout=2.0):
        calls.append(request)
        if request.get("action") == "adblock_reload":
            return {"status": "ok", "enabled": True, "blocked": 0, "rules": 77}
        return {"status": "error", "msg": "no daemon"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    p.parse(f"/fa sub add {source} mylist")
    out = term.output()
    assert "Added subscription 'mylist' (1 rule(s))" in out
    assert calls[-1] == {"action": "adblock_reload"}
    assert "Ad block rules reloaded: 77 rule(s)." in out

    term.lines.clear()
    p.parse("/fa sub list")
    assert "Adblock subscriptions (1):" in term.output()
    assert "mylist  rules=1" in term.output()
    assert str(source) in term.output()

    source.write_text("other-ads.example\n\n", encoding="utf-8")
    calls.clear()
    term.lines.clear()
    p.parse("/fa sub update mylist")
    assert "Updated subscription 'mylist'." in term.output()
    assert calls[-1] == {"action": "adblock_reload"}

    term.lines.clear()
    p.parse("/f adblock subscription update nope")
    assert "Error: no subscription 'nope'" in term.output()

    calls.clear()
    term.lines.clear()
    p.parse("/fa sub del mylist")
    assert "Removed subscription 'mylist'." in term.output()
    assert calls[-1] == {"action": "adblock_reload"}
    p.parse("/fa sub del mylist")
    assert "No subscription 'mylist'." in term.output()
    p.parse("/fa sub bogus")
    assert "Usage: /F ADBLOCK SUB" in term.output()
    p.parse("/fa sub list")
    assert "No adblock subscriptions." in term.output()
    p.parse("/fa sub add missing-file.txt")
    assert "Error: failed to add subscription:" in term.output()


def test_adblock_subscription_reload_when_daemon_down(parser, tmp_path, monkeypatch):
    p, term = parser
    source = tmp_path / "list.txt"
    source.write_text("ads.example\n", encoding="utf-8")
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda request, timeout=2.0: {"status": "error", "msg": "no daemon"},
    )
    p.parse(f"/fa sub add {source}")
    assert "will apply on the next start" in term.output()
