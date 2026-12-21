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

import os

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
    active_session = "main"
    private = set()

    def is_private(self, name):
        return name in self.private


@pytest.fixture
def parser(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    term = FakeTerm()
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    p = CommandParser(FakeSessions(), term, config)
    return p, term


def test_cmd_profile_set_lang_applies_without_restart(parser, monkeypatch):
    p, term = parser
    calls = []
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda req, timeout=2.0: calls.append(req) or {"status": "ok"},
    )
    p.cmd_profile("SET LANG ru")
    assert calls[-1]["action"] == "set_language"
    assert calls[-1]["lang"] == "ru"
    assert calls[-1]["accept_language"] == "ru,en;q=0.8"
    out = term.output()
    assert "Language set to: ru" in out
    assert "Restart" not in out


def test_cmd_profile_set_lang_auto(parser, monkeypatch):
    p, term = parser
    calls = []
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda req, timeout=2.0: calls.append(req) or {"status": "ok"},
    )
    p.cmd_profile("SET LANG auto")
    assert calls[-1]["action"] == "set_language"
    assert calls[-1]["lang"] is None
    assert calls[-1]["accept_language"] is None
    assert "auto (system default)" in term.output()


def test_cmd_profile_set_lang_falls_back_to_restart_message(parser, monkeypatch):
    p, term = parser
    monkeypatch.setattr(
        cp_module,
        "send_ipc",
        lambda req, timeout=2.0: {"status": "error", "msg": "daemon down"},
    )
    p.cmd_profile("SET LANG en")
    out = term.output()
    assert "Browser Error: daemon down" in out
    assert "Restart FRYVO" in out


class FakeProfile:
    def __init__(self):
        self.headers = []

    def setHttpAcceptLanguage(self, value):
        self.headers.append(value)


class FakeUrl:
    def __init__(self, value):
        self.value = value

    def isValid(self):
        return bool(self.value)

    def scheme(self):
        return self.value.split(":", 1)[0] if ":" in self.value else ""


class FakePage:
    def __init__(self, url):
        self._url = FakeUrl(url)

    def url(self):
        return self._url


class FakeWindow:
    def __init__(self, url):
        self.page = FakePage(url)
        self.reloads = 0

    def reload(self):
        self.reloads += 1


def test_daemon_set_language_updates_all_profiles_and_reloads_pages(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    shared = FakeProfile()
    private = FakeProfile()
    http_window = FakeWindow("https://example.com")
    blank_window = FakeWindow("about:blank")
    monkeypatch.setattr(bm, "_shared_profile", shared)
    monkeypatch.setattr(bm, "_private_profiles", {private})
    monkeypatch.setattr(
        bm, "windows", {"main": http_window, "other": blank_window, "empty": FakeWindow("")}
    )

    res = bm.handle_ipc_main_thread(
        {"action": "set_language", "accept_language": "ru,en;q=0.8"}
    )
    assert res == {"status": "ok"}
    assert shared.headers == ["ru,en;q=0.8"]
    assert private.headers == ["ru,en;q=0.8"]
    assert http_window.reloads == 1
    assert blank_window.reloads == 0


def test_daemon_set_language_accepts_lang_code_and_auto(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    shared = FakeProfile()
    private = FakeProfile()
    monkeypatch.setattr(bm, "_shared_profile", shared)
    monkeypatch.setattr(bm, "_private_profiles", {private})
    monkeypatch.setattr(bm, "windows", {})

    assert bm.handle_ipc_main_thread({"action": "set_language", "lang": "ru"}) == {
        "status": "ok"
    }
    assert shared.headers == ["ru,en;q=0.8"]
    assert private.headers == ["ru,en;q=0.8"]

    assert bm.handle_ipc_main_thread(
        {"action": "set_language", "accept_language": None}
    ) == {"status": "ok"}
    assert shared.headers[-1] == ""
    assert private.headers[-1] == ""


def test_daemon_set_language_rejects_non_string_values(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    shared = FakeProfile()
    monkeypatch.setattr(bm, "_shared_profile", shared)
    monkeypatch.setattr(bm, "_private_profiles", set())
    monkeypatch.setattr(bm, "windows", {})

    for request in (
        {"action": "set_language", "accept_language": 123},
        {"action": "set_language", "lang": 123},
    ):
        res = bm.handle_ipc_main_thread(request)
        assert res["status"] == "error"
    assert shared.headers == []


def test_daemon_rejects_non_string_session_name(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    res = bm.handle_ipc_main_thread({"action": "reload", "session": 123})
    assert res == {"status": "error", "msg": "Invalid session name"}


def test_daemon_set_language_lang_auto_resets_language(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    shared = FakeProfile()
    private = FakeProfile()
    monkeypatch.setattr(bm, "_shared_profile", shared)
    monkeypatch.setattr(bm, "_private_profiles", {private})
    monkeypatch.setattr(bm, "windows", {})

    assert bm.handle_ipc_main_thread({"action": "set_language", "lang": "ru"}) == {
        "status": "ok"
    }
    assert shared.headers[-1] == "ru,en;q=0.8"

    # Прямой IPC-запрос без CLI: auto/default/off = сброс на язык системы.
    for value in ("auto", "default", "off", "AUTO"):
        assert bm.handle_ipc_main_thread(
            {"action": "set_language", "lang": value}
        ) == {"status": "ok"}
        assert shared.headers[-1] == ""
        assert private.headers[-1] == ""
