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

from fryvo.core import command_parser as cp_module
from fryvo.core.command_parser import CommandParser
from fryvo.core.config import ConfigStore


class FakeTerm:
    def __init__(self, confirm_answer=True):
        self.lines = []
        self.confirm_answer = confirm_answer
        self.questions = []

    def print(self, text):
        self.lines.append(text)

    def print_raw(self, text):
        self.lines.append(text)

    def confirm(self, question):
        self.questions.append(question)
        return bool(self.confirm_answer)

    def output(self):
        return "\n".join(self.lines)


class FakeSessions:
    active_session = "main"
    private = set()
    sessions = ["main"]

    def is_private(self, name):
        return False


def make_parser(tmp_path, confirm_answer=True):
    term = FakeTerm(confirm_answer)
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    return CommandParser(FakeSessions(), term, config), term


def test_clear_cache_and_cookies_commands(tmp_path, monkeypatch):
    parser, term = make_parser(tmp_path)
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        action = request.get("action")
        if action == "clear_cache":
            return {"status": "ok", "profiles": 2}
        if action == "clear_cookies":
            return {"status": "ok", "pages": 1, "origin": request.get("origin")}
        if action == "clear_site_data":
            return {"status": "ok", "pages": 1, "origin": request.get("origin")}
        if action == "clear_logins":
            return {"status": "ok"}
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)

    parser.parse("/f clear cache")
    assert calls[-1] == {"action": "clear_cache"}
    assert "HTTP cache cleared" in term.output()

    parser.parse("/f clear cookies")
    assert calls[-1] == {"action": "clear_cookies", "origin": None}
    assert "All cookies cleared" in term.output()
    assert "Warning:" in term.questions[-1]

    parser.parse("/f clear cookies https://a.example/path")
    assert calls[-1] == {
        "action": "clear_cookies",
        "origin": "https://a.example",
    }
    assert "Cookies for https://a.example cleared" in term.output()
    assert "HttpOnly" in term.output()

    parser.parse("/f clear site a.example")
    assert calls[-1] == {
        "action": "clear_site_data",
        "origin": "https://a.example",
    }
    assert "Site data for https://a.example" in term.output()

    parser.parse("/f clear nope")
    assert "Usage: /F CLEAR" in term.output()


def test_clear_cancel_and_validation(tmp_path, monkeypatch):
    parser, term = make_parser(tmp_path, confirm_answer=False)
    calls = []
    monkeypatch.setattr(
        cp_module, "send_ipc",
        lambda request, timeout=2.0: calls.append(request) or {"status": "ok"},
    )
    parser.parse("/f clear cookies")
    parser.parse("/f clear site a.example")
    parser.parse("/f clear all")
    assert calls == []
    assert term.output().count("Cancelled.") == 3
    parser.parse("/f clear site file:///x")
    assert "invalid origin" in term.output()


def test_daemon_clear_cache_and_origin_scripts(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeCookieStore:
        def __init__(self):
            self.all = 0

        def deleteAllCookies(self):
            self.all += 1

        def deleteSessionCookies(self):
            self.session = True

    class FakeProfile:
        def __init__(self):
            self.cache = 0
            self.store = FakeCookieStore()

        def clearHttpCache(self):
            self.cache += 1

        def cookieStore(self):
            return self.store

    profile = FakeProfile()

    class FakePage:
        def __init__(self):
            self.scripts = []

        def runJavaScript(self, script):
            self.scripts.append(script)

    class FakeWin:
        def __init__(self, url):
            self.url = url
            self.page = FakePage()

        def current_url(self):
            return self.url

    win_a = FakeWin("https://a.example/login")
    win_b = FakeWin("https://b.example/")
    monkeypatch.setattr(bm, "_all_profiles", lambda: [profile])
    monkeypatch.setattr(bm, "windows", {"a": win_a, "b": win_b})

    assert bm.handle_ipc_main_thread({"action": "clear_cache"}) == {
        "status": "ok",
        "profiles": 1,
    }
    assert profile.cache == 1

    res = bm.handle_ipc_main_thread({
        "action": "clear_cookies",
        "origin": "https://a.example",
    })
    assert res["status"] == "ok" and res["pages"] == 1
    assert len(win_a.page.scripts) == 1
    assert "document.cookie" in win_a.page.scripts[0]
    assert win_b.page.scripts == []

    res = bm.handle_ipc_main_thread({
        "action": "clear_site_data",
        "origin": "https://a.example",
    })
    assert res["pages"] == 1
    script = win_a.page.scripts[-1]
    assert "localStorage.clear()" in script
    assert "indexedDB" in script
    assert "https://a.example" in script

    res = bm.handle_ipc_main_thread({"action": "clear_cookies"})
    assert res["status"] == "ok"
    assert profile.store.all == 1
