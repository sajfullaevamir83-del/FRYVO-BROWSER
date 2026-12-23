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

from fryvo.core import session_manager as sm_module
from fryvo.core.config import ConfigStore
from fryvo.core.session_manager import SessionManager


class FakeTerm:
    def __init__(self):
        self.lines = []

    def print(self, text):
        self.lines.append(text)

    def output(self):
        return "\n".join(self.lines)


@pytest.fixture
def fake_ipc(monkeypatch):
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        return {"status": "ok"}

    monkeypatch.setattr(sm_module, "send_ipc", fake_send)
    return calls


@pytest.fixture
def config(tmp_path):
    return ConfigStore(str(tmp_path / "config.json"))


def test_defaults_to_main(config, fake_ipc):
    sm = SessionManager(config)
    assert sm.sessions == ["main"]
    assert sm.active_session == "main"
    assert config.data["sessions"] == ["main"]
    assert config.data["active_session"] == "main"


def test_create_validates_and_persists(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()

    sm.create("study", term)
    assert sm.sessions == ["main", "study"]
    assert fake_ipc[-1] == {
        "action": "create_session",
        "session": "study",
        "private": False,
    }
    assert config.data["sessions"] == ["main", "study"]

    sm.create("study", term)
    assert "already exists" in term.output()

    term = FakeTerm()
    sm.create("../evil", term)
    assert "may only contain" in term.output()
    assert "../evil" not in sm.sessions

    term = FakeTerm()
    sm.create("", term)
    assert "Missing argument" in term.output()

    term = FakeTerm()
    sm.create("x FLAG", term)
    assert "Usage" in term.output()


def test_private_workspace_not_persisted(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("secret PRIVATE", term)
    assert "secret" in sm.sessions
    assert sm.is_private("secret")
    assert config.data["sessions"] == ["main"]
    assert fake_ipc[-1]["private"] is True

    # после перезапуска приватных пространств нет
    restarted = SessionManager(ConfigStore(config.path))
    assert restarted.sessions == ["main"]
    assert not restarted.is_private("secret")


def test_create_private_auto_names(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create_private("", term)
    sm.create_private("", term)
    assert "private1" in sm.sessions
    assert "private2" in sm.sessions
    assert sm.is_private("private1")

    sm.create_private("named", term)
    assert "named" in sm.sessions and sm.is_private("named")


def test_use_switches_and_persists(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    sm.use("work", term)
    assert sm.active_session == "work"
    assert config.data["active_session"] == "work"

    term = FakeTerm()
    sm.use("missing", term)
    assert "not found" in term.output()
    assert sm.active_session == "work"


def test_use_private_keeps_last_normal_active_in_config(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    sm.use("work", term)
    sm.create_private("", term)
    sm.use("private1", term)
    assert sm.active_session == "private1"
    assert config.data["active_session"] == "work"
    assert "private1" not in config.data["sessions"]


def test_use_private_then_close_returns_to_normal(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create_private("", term)
    sm.use("private1", term)
    sm.close("private1", term)
    assert "private1" not in sm.sessions
    assert sm.active_session == "main"
    assert "wiped" in term.output()


def test_close_active_switches_to_other(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    sm.use("work", term)
    sm.close("work", term)
    assert sm.sessions == ["main"]
    assert sm.active_session == "main"
    assert "Switched to workspace: main" in term.output()


def test_close_last_normal_recreates_main(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.close("main", term)
    assert sm.sessions == ["main"]
    assert sm.active_session == "main"
    assert "Reset workspace: main" in term.output()


def test_close_unknown_and_missing(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.close("nope", term)
    assert "not found" in term.output()

    term = FakeTerm()
    sm.close("", term)
    assert "Missing argument" in term.output()


def test_ipc_error_does_not_change_state(config, monkeypatch):
    def failing_send(request, timeout=2.0):
        return {"status": "error", "msg": "boom"}

    monkeypatch.setattr(sm_module, "send_ipc", failing_send)
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    assert "IPC Error" in term.output()
    assert "work" not in sm.sessions

    term = FakeTerm()
    sm.use("main", term)
    assert sm.active_session == "main"


def test_list_sessions_shows_urls_and_private_tag(config, fake_ipc, monkeypatch):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    sm.create_private("", term)

    def info_send(request, timeout=2.0):
        if request.get("action") == "get_sessions_info":
            return {
                "status": "ok",
                "sessions": [
                    {
                        "name": "work",
                        "url": "https://work.example",
                        "title": "Work Page",
                    },
                    {"name": "main", "url": "New Tab", "title": ""},
                ],
            }
        return {"status": "ok"}

    monkeypatch.setattr(sm_module, "send_ipc", info_send)
    sm.list_sessions(term)
    out = term.output()
    assert "main" in out
    assert "Work Page — https://work.example" in out
    assert "private1" in out
    assert "(private)" in out


def test_restart_restores_sessions_and_active(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    sm.use("work", term)

    restarted = SessionManager(ConfigStore(config.path))
    assert restarted.sessions == ["main", "work"]
    assert restarted.active_session == "work"


def test_saved_active_missing_falls_back_to_first_session(config, fake_ipc):
    config.data["sessions"] = ["a", "b"]
    config.data["active_session"] = "gone"
    sm = SessionManager(config)
    assert sm.active_session == "a"
    assert config.data["active_session"] == "a"


def test_invalid_saved_sessions_are_ignored(config, fake_ipc):
    config.data["sessions"] = "not-a-list"
    config.data["active_session"] = "main"
    sm = SessionManager(config)
    assert sm.sessions == ["main"]
    assert sm.active_session == "main"

    config.data["sessions"] = ["a", "../evil", "a", 42, "", "b"]
    config.data["active_session"] = ["unhashable"]
    sm = SessionManager(config)
    assert sm.sessions == ["a", "b"]
    assert sm.active_session == "a"


def test_two_instances_do_not_lose_each_others_workspaces(tmp_path, fake_ipc):
    path = tmp_path / "config.json"
    first = SessionManager(ConfigStore(str(path)))
    second = SessionManager(ConfigStore(str(path)))

    first.create("work", FakeTerm())
    second.create("study", FakeTerm())

    final = ConfigStore(str(path))
    assert final.data["sessions"] == ["main", "work", "study"]

    # второй экземпляр подтягивает пространство, созданное первым
    second.use("work", FakeTerm())
    assert second.active_session == "work"
    assert ConfigStore(str(path)).data["active_session"] == "work"

    # первый видит изменения второго при следующей операции
    first.use("study", FakeTerm())
    assert "study" in first.sessions
    assert first.active_session == "study"


def test_list_sessions_marks_sleeping_and_not_open(config, fake_ipc, monkeypatch):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    sm.create_private("", term)

    def info_send(request, timeout=2.0):
        if request.get("action") == "get_sessions_info":
            return {
                "status": "ok",
                "sessions": [
                    {
                        "name": "work",
                        "url": "https://work.example",
                        "title": "Work Page",
                        "has_window": True,
                        "sleeping": True,
                    },
                    {
                        "name": "main",
                        "url": "https://saved.example",
                        "title": "Saved Page",
                        "has_window": False,
                        "sleeping": True,
                    },
                ],
            }
        return {"status": "ok"}

    monkeypatch.setattr(sm_module, "send_ipc", info_send)
    sm.list_sessions(term)
    out = term.output()
    assert "Work Page — https://work.example  (sleeping)" in out
    assert "Saved Page — https://saved.example  (not open)" in out
    assert "private1" in out and "(not open)" in out


def test_sleep_keeps_workspace_and_switches_active(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    sm.use("work", term)
    fake_ipc.clear()

    sm.sleep("work", term)

    assert sm.sessions == ["main", "work"]
    assert config.data["sessions"] == ["main", "work"]
    assert sm.active_session == "main"
    assert fake_ipc == [
        {"action": "use_session", "session": "main", "private": False},
        {"action": "sleep_session", "session": "work"},
    ]
    out = term.output()
    assert "Closed workspace window: work" in out
    assert "kept; wake with /f workspace use work" in out
    assert "Switched to workspace: main" in out


def test_sleep_inactive_does_not_switch_or_delete(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create("work", term)
    sm.use("work", term)
    fake_ipc.clear()
    term.lines.clear()

    sm.sleep("main", term)

    assert sm.active_session == "work"
    assert sm.sessions == ["main", "work"]
    assert fake_ipc == [{"action": "sleep_session", "session": "main"}]
    assert "Switched" not in term.output()


def test_sleep_private_stays_in_memory_until_daemon_exit(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.create_private("", term)
    sm.use("private1", term)
    fake_ipc.clear()

    sm.sleep("private1", term)

    assert "private1" in sm.sessions
    assert "private1" in sm.private
    assert sm.active_session == "main"
    assert "private1" not in config.data["sessions"]
    assert {"action": "sleep_session", "session": "private1"} in fake_ipc


def test_sleep_unknown_and_missing(config, fake_ipc):
    sm = SessionManager(config)
    term = FakeTerm()
    sm.sleep("nope", term)
    assert "not found" in term.output()

    term = FakeTerm()
    sm.sleep("", term)
    assert "Missing argument" in term.output()
