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


class FakeUrl:
    def __init__(self, value):
        self.value = value

    def toString(self):
        return self.value

    def scheme(self):
        return self.value.split(":", 1)[0]


class FakePage:
    def __init__(self, loading=False):
        self.loading = loading

    def isLoading(self):
        return self.loading


def test_traversal_navigation_does_not_record_history(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    monkeypatch.setattr(bm, "_save_window_state", lambda *a, **k: None)
    recorded = []

    class FakeWin:
        name = "main"
        private = False
        page = FakePage()
        _skip_record = False
        _traversal_pending = True

        def _record_visit(self, url):
            recorded.append(url)

    win = FakeWin()
    bm.SessionWindow._on_url_changed(win, FakeUrl("https://back.example"))
    assert recorded == []
    assert win._traversal_pending is False

    bm.SessionWindow._on_url_changed(win, FakeUrl("https://next.example"))
    assert recorded == ["https://next.example"]


def test_normal_url_change_records_and_loading_does_not(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    monkeypatch.setattr(bm, "_save_window_state", lambda *a, **k: None)
    recorded = []

    class FakeWin:
        name = "main"
        private = False
        page = FakePage(loading=True)
        _skip_record = False
        _traversal_pending = False

        def _record_visit(self, url):
            recorded.append(url)

    win = FakeWin()
    bm.SessionWindow._on_url_changed(win, FakeUrl("https://loading.example"))
    assert recorded == []
    win.page.loading = False
    bm.SessionWindow._on_url_changed(win, FakeUrl("https://done.example"))
    assert recorded == ["https://done.example"]


def test_load_failure_sets_last_error_and_success_clears(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    monkeypatch.setattr(bm, "_save_window_state", lambda *a, **k: None)
    recorded = []

    class FakeWin:
        name = "main"
        private = False
        _skip_record = False
        _traversal_pending = False
        last_error = ""

        def current_url(self):
            return "https://bad.example"

        def _record_visit(self, url):
            recorded.append(url)

    win = FakeWin()
    bm.SessionWindow._on_load_finished(win, False)
    assert win.last_error == "https://bad.example"
    assert recorded == []

    bm.SessionWindow._on_load_finished(win, True)
    assert win.last_error == ""
    assert recorded == ["https://bad.example"]


def test_stop_and_hard_reload_trigger_web_actions():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    calls = []

    class FakePage:
        def triggerAction(self, action):
            calls.append(action)

    class FakeWin:
        page = FakePage()
        _find_text = "old search"

    win = FakeWin()
    bm.SessionWindow.stop(win)
    bm.SessionWindow.hard_reload(win)
    actions = bm.QWebEnginePage.WebAction
    assert calls == [actions.Stop, actions.ReloadAndBypassCache]
    assert win._find_text == ""


def test_ipc_stop_and_hard_reload_dispatch(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        stopped = False
        reloaded = False

        def stop(self):
            self.stopped = True

        def hard_reload(self):
            self.reloaded = True

    win = FakeWin()
    monkeypatch.setattr(bm, "windows", {"main": win})
    assert bm.handle_ipc_main_thread({"action": "stop", "session": "main"}) == {
        "status": "ok"
    }
    assert bm.handle_ipc_main_thread(
        {"action": "hard_reload", "session": "main"}
    ) == {"status": "ok"}
    assert win.stopped is True
    assert win.reloaded is True

    # Нет окна (пространство ещё не открывалось) - не ошибка, как back/reload.
    assert bm.handle_ipc_main_thread({"action": "stop", "session": "other"}) == {
        "status": "ok"
    }
    assert bm.handle_ipc_main_thread(
        {"action": "hard_reload", "session": "other"}
    ) == {"status": "ok"}
    assert bm.handle_ipc_main_thread({"action": "stop", "session": "../bad"})[
        "status"
    ] == "error"


def test_load_finished_skips_record_during_traversal(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    monkeypatch.setattr(bm, "_save_window_state", lambda *a, **k: None)
    recorded = []

    class FakeWin:
        name = "main"
        private = False
        _skip_record = False
        _traversal_pending = True
        last_error = ""

        def current_url(self):
            return "https://back.example"

        def _record_visit(self, url):
            recorded.append(url)

    win = FakeWin()
    bm.SessionWindow._on_load_finished(win, True)
    assert recorded == []
    assert win._traversal_pending is False
