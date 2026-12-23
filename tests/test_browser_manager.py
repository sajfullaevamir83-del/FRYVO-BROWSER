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


def test_navigation_shortcuts_map_to_window_methods():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    assert dict(bm.NAVIGATION_SHORTCUTS) == {
        "F5": "reload",
        "Ctrl+R": "reload",
        "Alt+Left": "back",
        "Alt+Right": "forward",
    }
    for handler in set(dict(bm.NAVIGATION_SHORTCUTS).values()):
        assert callable(getattr(bm.SessionWindow, handler))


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


def test_mute_methods_toggle_existing_page():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakePage:
        def __init__(self):
            self.muted = False
            self.calls = []

        def isAudioMuted(self):
            return self.muted

        def setAudioMuted(self, muted):
            self.calls.append(muted)
            self.muted = bool(muted)

    class FakeWin:
        # private=True: сохранение состояния на диск здесь не тестируется
        name = "main"
        private = True
        page = FakePage()
        is_muted = bm.SessionWindow.is_muted
        set_muted = bm.SessionWindow.set_muted
        toggle_mute = bm.SessionWindow.toggle_mute

    win = FakeWin()
    assert win.is_muted() is False
    assert win.set_muted(True) is True
    assert win.is_muted() is True
    assert win.toggle_mute() is False
    assert win.toggle_mute() is True
    assert win.page.calls == [True, False, True]


def test_zoom_and_mute_save_workspace_state(monkeypatch):
    """Масштаб и звук пространства пишутся в его состояние на диске."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    saved = []
    monkeypatch.setattr(
        bm, "_save_window_state", lambda name, win=None: saved.append(name)
    )

    class FakeView:
        def setZoomFactor(self, factor):
            self.factor = factor

    class FakePage:
        def __init__(self):
            self.muted = False

        def setAudioMuted(self, muted):
            self.muted = bool(muted)

        def isAudioMuted(self):
            return self.muted

    class FakeWin:
        name = "main"
        private = False
        ZOOM_MIN = bm.SessionWindow.ZOOM_MIN
        ZOOM_MAX = bm.SessionWindow.ZOOM_MAX
        view = FakeView()
        page = FakePage()
        is_muted = bm.SessionWindow.is_muted

    win = FakeWin()
    assert bm.SessionWindow.set_zoom_factor(win, 1.5) == 1.5
    assert bm.SessionWindow.set_muted(win, True) is True
    assert saved == ["main", "main"]

    # Приватное пространство состояние на диск не пишет
    saved.clear()
    private = FakeWin()
    private.name = "incognito"
    private.private = True
    bm.SessionWindow.set_zoom_factor(private, 2.0)
    bm.SessionWindow.set_muted(private, True)
    assert saved == []


def test_workspace_state_written_as_private_file(monkeypatch, tmp_path):
    """Состояние воркспейсов пишется файлом 0600 в каталоге 0700."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    path = tmp_path / "state" / "fryvo" / "workspaces.json"
    monkeypatch.setattr(bm, "workspaces_state_path", lambda: path)

    bm._write_workspace_state(
        {
            "main": {
                "url": "https://example.com",
                "title": "Example",
                "zoom": 125,
                "muted": True,
            }
        }
    )

    assert path.is_file()
    assert not path.is_dir()
    assert (path.stat().st_mode & 0o777) == 0o600
    assert (path.parent.stat().st_mode & 0o777) == 0o700
    loaded = bm._load_workspace_state()
    assert loaded["main"]["zoom"] == 125
    assert loaded["main"]["muted"] is True


def test_ipc_mute_dispatch_validation(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        def __init__(self):
            self.muted = False

        def is_muted(self):
            return self.muted

        def set_muted(self, value):
            self.muted = bool(value)
            return self.muted

        def toggle_mute(self):
            self.muted = not self.muted
            return self.muted

    win = FakeWin()
    monkeypatch.setattr(bm, "windows", {"main": win})

    res = bm.handle_ipc_main_thread(
        {"action": "mute", "session": "main", "mode": "on"}
    )
    assert res == {"status": "ok", "muted": True}
    assert win.muted is True

    res = bm.handle_ipc_main_thread(
        {"action": "mute", "session": "main", "mode": "off"}
    )
    assert res == {"status": "ok", "muted": False}

    res = bm.handle_ipc_main_thread({"action": "mute", "session": "main"})
    assert res == {"status": "ok", "muted": True}

    res = bm.handle_ipc_main_thread(
        {"action": "mute", "session": "main", "mode": "toggle"}
    )
    assert res == {"status": "ok", "muted": False}

    res = bm.handle_ipc_main_thread(
        {"action": "mute", "session": "main", "muted": True}
    )
    assert res == {"status": "ok", "muted": True}

    res = bm.handle_ipc_main_thread(
        {"action": "mute", "session": "main", "muted": "yes"}
    )
    assert res["status"] == "error"

    res = bm.handle_ipc_main_thread(
        {"action": "mute", "session": "main", "mode": 5}
    )
    assert res["status"] == "error"

    res = bm.handle_ipc_main_thread(
        {"action": "mute", "session": "main", "mode": "bogus"}
    )
    assert res["status"] == "error"

    res = bm.handle_ipc_main_thread(
        {"action": "mute", "session": "missing", "mode": "on"}
    )
    assert res["status"] == "error"


def test_sessions_info_contains_muted(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        def current_url(self):
            return "https://example.com"

        def current_title(self):
            return "Example"

        def zoom_percent(self):
            return 100

        def is_muted(self):
            return True

        def is_sleeping(self):
            return True

    monkeypatch.setattr(bm, "windows", {"main": FakeWin()})
    monkeypatch.setattr(
        bm,
        "_load_workspace_state",
        lambda: {"saved": {"url": "https://saved.example", "title": "Saved"}},
    )
    res = bm.handle_ipc_main_thread({"action": "get_sessions_info"})
    info = {s["name"]: s for s in res["sessions"]}
    assert info["main"]["muted"] is True
    assert info["main"]["sleeping"] is True
    assert info["main"]["has_window"] is True
    assert info["saved"]["muted"] is False
    assert info["saved"]["sleeping"] is True
    assert info["saved"]["has_window"] is False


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


def test_adblock_interceptor_blocks_subresources_not_main_frame(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm
    from PyQt6.QtWebEngineCore import QWebEngineUrlRequestInfo

    ResourceType = QWebEngineUrlRequestInfo.ResourceType

    class FakeInfo:
        def __init__(self, url, kind):
            self.url = url
            self.kind = kind
            self.blocked = False

        def requestUrl(self):
            return FakeUrl(self.url)

        def resourceType(self):
            return self.kind

        def block(self, value):
            self.blocked = bool(value)

    checked = []

    class FakeController:
        def should_block(self, url):
            checked.append(url)
            return "doubleclick" in url

    monkeypatch.setattr(bm, "adblock", FakeController())
    interceptor = bm.AdBlockInterceptor()

    script = FakeInfo(
        "https://ad.doubleclick.net/banner.js", ResourceType.ResourceTypeScript
    )
    interceptor.interceptRequest(script)
    assert script.blocked is True

    # Переход по адресу не блокируется, даже если домен в списке.
    navigation = FakeInfo(
        "https://doubleclick.net/page", ResourceType.ResourceTypeMainFrame
    )
    interceptor.interceptRequest(navigation)
    assert navigation.blocked is False
    assert checked == ["https://ad.doubleclick.net/banner.js"]


def test_adblock_interceptor_survives_broken_request(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class BrokenInfo:
        def resourceType(self):
            raise RuntimeError("gone")

    # Ошибка в сетевом потоке не должна пробрасываться наружу.
    bm.AdBlockInterceptor().interceptRequest(BrokenInfo())


def test_install_adblock_reuses_interceptor_for_all_profiles(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeProfile:
        def __init__(self):
            self.interceptor = None

        def setUrlRequestInterceptor(self, value):
            self.interceptor = value

    monkeypatch.setattr(bm, "_adblock_interceptor", None)
    shared, private = FakeProfile(), FakeProfile()
    bm._install_adblock(shared)
    bm._install_adblock(private)
    assert isinstance(shared.interceptor, bm.AdBlockInterceptor)
    assert shared.interceptor is private.interceptor


def test_ipc_adblock_dispatch_validation_and_status(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeController:
        def __init__(self):
            self.enabled = True
            self.blocked = 3
            self.rules = 40

        def set_enabled(self, value):
            self.enabled = bool(value)
            return self.enabled

        def status(self):
            return {
                "enabled": self.enabled,
                "blocked": self.blocked,
                "rules": self.rules,
            }

        def reload_rules(self):
            self.rules += 1
            return self.status()

    controller = FakeController()
    monkeypatch.setattr(bm, "adblock", controller)

    res = bm.handle_ipc_main_thread({"action": "adblock", "enabled": False})
    assert res == {"status": "ok", "enabled": False, "blocked": 3, "rules": 40}
    assert controller.enabled is False

    res = bm.handle_ipc_main_thread({"action": "adblock", "enabled": "yes"})
    assert res["status"] == "error"

    res = bm.handle_ipc_main_thread({"action": "adblock_status"})
    assert res["status"] == "ok"
    assert res["enabled"] is False

    res = bm.handle_ipc_main_thread({"action": "adblock_reload"})
    assert res["status"] == "ok"
    assert res["rules"] == 41


def test_ipc_close_private_session_uses_close_event(monkeypatch):
    """Закрытие приватного workspace через /fwd должно стирать профиль,
    а не только скрывать окно отложенным deleteLater()."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        def __init__(self, private):
            self.private = private
            self.closed = False
            self.hidden = False
            self.deleted = False

        def close(self):
            self.closed = True

        def hide(self):
            self.hidden = True

        def deleteLater(self):
            self.deleted = True

    private_win = FakeWin(True)
    normal_win = FakeWin(False)
    monkeypatch.setattr(bm, "windows", {"priv": private_win, "work": normal_win})
    monkeypatch.setattr(bm, "_forget_window_state", lambda name: None)

    res = bm.handle_ipc_main_thread({"action": "close_session", "session": "priv"})
    assert res == {"status": "ok"}
    assert private_win.closed is True
    assert private_win.deleted is False
    assert "priv" not in bm.windows

    res = bm.handle_ipc_main_thread({"action": "close_session", "session": "work"})
    assert res == {"status": "ok"}
    assert normal_win.hidden is True
    assert normal_win.deleted is True
    assert "work" not in bm.windows


def test_discard_page_after_window_deleted_is_safe():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class DeletedWin:
        _page_discarded = False

        def isVisible(self):
            raise RuntimeError("wrapped C/C++ object has been deleted")

    # Таймер скрытия мог сработать после deleteLater() - не должен падать.
    assert bm.SessionWindow._discard_page(DeletedWin()) is None


def test_interceptor_sets_privacy_headers_and_blocks_pings(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeUrl:
        def __init__(self, value):
            self.value = value

        def toString(self):
            return self.value

    class FakeInfo:
        def __init__(self, resource_type, target, first_party):
            self._type = resource_type
            self._target = FakeUrl(target)
            self._first = FakeUrl(first_party)
            self.headers = {}
            self.blocked = False

        def resourceType(self):
            return self._type

        def requestUrl(self):
            return self._target

        def firstPartyUrl(self):
            return self._first

        def setHttpHeader(self, name, value):
            self.headers[name.decode()] = value.decode()

        def block(self, flag):
            self.blocked = flag

    types = bm.QWebEngineUrlRequestInfo.ResourceType
    info = FakeInfo(
        types.ResourceTypeXhr,
        "https://cdn.example/app.js",
        "https://site.example/page?token=secret",
    )
    bm.AdBlockInterceptor().interceptRequest(info)
    assert info.headers["DNT"] == "1"
    assert info.headers["Sec-GPC"] == "1"
    assert info.headers["Referer"] == "https://site.example/"
    assert info.blocked is False

    private_info = FakeInfo(
        types.ResourceTypeXhr,
        "https://cdn.example/app.js",
        "https://site.example/page",
    )
    bm.AdBlockInterceptor(private=True).interceptRequest(private_info)
    assert private_info.headers["Referer"] == ""

    ping = FakeInfo(
        types.ResourceTypePing,
        "https://tracker.example/ping",
        "https://site.example/page",
    )
    bm.AdBlockInterceptor().interceptRequest(ping)
    assert ping.blocked is True


def test_install_adblock_blocks_third_party_cookies_and_separates_private(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeStore:
        def __init__(self):
            self.cookie_filter = None

        def setCookieFilter(self, callback):
            self.cookie_filter = callback

    class FakeProfile:
        def __init__(self):
            self.interceptor = None
            self.store = FakeStore()

        def setUrlRequestInterceptor(self, value):
            self.interceptor = value

        def cookieStore(self):
            return self.store

    monkeypatch.setattr(bm, "_adblock_interceptor", None)
    monkeypatch.setattr(bm, "_private_adblock_interceptor", None)
    shared, private = FakeProfile(), FakeProfile()
    bm._install_adblock(shared)
    bm._install_adblock(private, private=True)
    assert isinstance(shared.interceptor, bm.AdBlockInterceptor)
    assert shared.interceptor is not private.interceptor
    assert shared.interceptor.private is False
    assert private.interceptor.private is True
    assert shared.store.cookie_filter is not None
    assert shared.store.cookie_filter is private.store.cookie_filter


def test_log_rotation_keeps_private_permissions(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm
    import logging

    log = tmp_path / "daemon.log"
    handler = bm._PrivateRotatingFileHandler(
        log, maxBytes=50, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger("fryvo-test-rotation")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(handler)
    try:
        for i in range(20):
            logger.info("line %d with padding to force rotation", i)
        assert (os.stat(log).st_mode & 0o777) == 0o600
        backup = tmp_path / "daemon.log.1"
        if backup.exists():
            assert (os.stat(backup).st_mode & 0o777) == 0o600
    finally:
        logger.removeHandler(handler)
        handler.close()


def test_low_ram_unload_destroys_page_and_remembers_state():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeUrl:
        def toString(self):
            return "https://example.com/page"

    class FakePage:
        def __init__(self):
            self.deleted = False

        def url(self):
            return FakeUrl()

        def title(self):
            return "Example"

        def isAudioMuted(self):
            return True

        def deleteLater(self):
            self.deleted = True

    class FakeView:
        def __init__(self):
            self.deleted = False

        def zoomFactor(self):
            return 1.5

        def deleteLater(self):
            self.deleted = True

    class FakeWin:
        name = "main"
        private = True
        _unloaded = False
        _page_discarded = False
        _closing = False
        _unloaded_url = "about:blank"
        _unloaded_title = ""
        _unloaded_zoom = 1.0
        _unloaded_muted = False
        page = FakePage()
        view = FakeView()
        current_url = bm.SessionWindow.current_url
        current_title = bm.SessionWindow.current_title
        _unload_page = bm.SessionWindow._unload_page
        is_unloaded = bm.SessionWindow.is_unloaded
        is_sleeping = bm.SessionWindow.is_sleeping

        def isVisible(self):
            return False

        def takeCentralWidget(self):
            return None

    win = FakeWin()
    old_page, old_view = win.page, win.view
    assert bm.SessionWindow._unload_page(win) is True
    assert win.page is None and win.view is None
    assert old_page.deleted and old_view.deleted
    assert win.is_unloaded() is True
    assert win.is_sleeping() is True
    assert win.current_url() == "https://example.com/page"
    assert win.current_title() == "Example"
    # Повторная выгрузка уже выгруженного окна безопасна.
    assert bm.SessionWindow._unload_page(win) is False


def test_unloaded_page_keeps_zoom_and_mute_without_qt_objects():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        name = "main"
        private = True
        page = None
        view = None
        _unloaded = True
        _unloaded_url = "https://github.com/"
        _unloaded_title = "GitHub"
        _unloaded_zoom = 1.25
        _unloaded_muted = True
        current_url = bm.SessionWindow.current_url
        current_title = bm.SessionWindow.current_title
        is_muted = bm.SessionWindow.is_muted
        set_muted = bm.SessionWindow.set_muted
        zoom_percent = bm.SessionWindow.zoom_percent
        _zoom_factor = bm.SessionWindow._zoom_factor
        set_zoom_factor = bm.SessionWindow.set_zoom_factor
        ZOOM_MIN = bm.SessionWindow.ZOOM_MIN
        ZOOM_MAX = bm.SessionWindow.ZOOM_MAX

    win = FakeWin()
    assert win.current_url() == "https://github.com/"
    assert win.current_title() == "GitHub"
    assert win.is_muted() is True
    assert win.zoom_percent() == 125
    assert win.set_zoom_factor(2.0) == 2.0
    assert win._unloaded_zoom == 2.0
    assert win.set_muted(False) is False
    assert win._unloaded_muted is False


def test_ensure_page_restores_url_and_skips_history(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakePage:
        def __init__(self):
            self.urls = []

        def setUrl(self, url):
            self.urls.append(url.toString())

    class FakeWin:
        name = "work"
        private = True
        _unloaded = True
        _page_discarded = True
        _unloaded_url = "https://saved.example/x"
        _unloaded_zoom = 1.25
        _unloaded_muted = True
        _restoring = False
        _skip_record = False
        _ensure_page = bm.SessionWindow._ensure_page

    # Подменяем создание реального QWebEnginePage лёгкой заглушкой.
    created = []

    win = FakeWin()

    def fake_create():
        created.append(True)
        win.page = FakePage()
        win.view = None

    win._create_page = fake_create
    bm.SessionWindow._ensure_page(win)
    assert created == [True]
    assert win._unloaded is False
    assert win._page_discarded is False
    assert win._skip_record is True
    assert win.page.urls == ["https://saved.example/x"]


def test_private_page_destroy_keeps_profile_until_real_close(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    released = []
    monkeypatch.setattr(
        bm, "_release_private_profile", lambda profile: released.append(profile)
    )

    class FakeWin:
        private = True
        _closing = False
        profile = object()

    win = FakeWin()
    bm.SessionWindow._on_page_destroyed(win)
    assert released == []
    win._closing = True
    bm.SessionWindow._on_page_destroyed(win)
    assert released == [win.profile]


def test_memory_guard_unloads_only_sleeping_workspaces(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        def __init__(self, visible=False, unloaded=False):
            self.visible = visible
            self.unloaded = unloaded
            self.unloaded_calls = 0

        def isVisible(self):
            return self.visible

        def is_unloaded(self):
            return self.unloaded

        def unload_now(self):
            if self.visible:
                return False
            self.unloaded_calls += 1
            self.unloaded = True
            return True

    hidden = FakeWin(visible=False)
    visible = FakeWin(visible=True)
    sleeping = FakeWin(visible=False, unloaded=True)
    monkeypatch.setattr(bm, "windows", {"h": hidden, "v": visible, "s": sleeping})
    monkeypatch.setattr(bm, "_LOW_RAM_CACHE", True)
    monkeypatch.setattr(
        bm,
        "system_memory",
        lambda: {
            "system_total": 1024**3,
            "system_available": 80 * 1024**2,
        },
    )
    assert bm.memory_guard_tick(now=100.0) == 1
    assert hidden.unloaded_calls == 1
    assert visible.unloaded_calls == 0
    assert sleeping.unloaded_calls == 0

    # При достатке памяти и в выключенном low-RAM режиме ничего не трогаем.
    monkeypatch.setattr(
        bm,
        "system_memory",
        lambda: {
            "system_total": 1024**3,
            "system_available": 500 * 1024**2,
        },
    )
    assert bm.memory_guard_tick(now=200.0) == 0
    monkeypatch.setattr(bm, "_LOW_RAM_CACHE", False)
    assert bm.memory_guard_tick(now=300.0) == 0


def test_ipc_sleep_session_keeps_window_and_does_not_forget_state(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        def __init__(self):
            self.slept = 0

        def sleep(self):
            self.slept += 1

    win = FakeWin()
    monkeypatch.setattr(bm, "windows", {"work": win})

    def fail_forget(name):
        raise AssertionError("sleep_session must not delete workspace state")

    monkeypatch.setattr(bm, "_forget_window_state", fail_forget)
    res = bm.handle_ipc_main_thread(
        {"action": "sleep_session", "session": "work"}
    )
    assert res == {"status": "ok"}
    assert win.slept == 1
    assert "work" in bm.windows
    assert bm.windows["work"] is win

    # Неоткрытое окно: команда идемпотентна и не падает.
    res = bm.handle_ipc_main_thread(
        {"action": "sleep_session", "session": "not-open"}
    )
    assert res == {"status": "ok"}


def test_renderer_crash_recovers_visible_page_with_backoff(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeTimer:
        def __init__(self):
            self.active = False
            self.starts = []
            self.stops = 0

        def isActive(self):
            return self.active

        def start(self, ms):
            self.active = True
            self.starts.append(ms)

        def stop(self):
            self.active = False
            self.stops += 1

    class FakePage:
        def __init__(self):
            self.actions = []

        def triggerAction(self, action):
            self.actions.append(action)

    class FakeWin:
        name = "main"
        private = False
        _closing = False
        _unloaded = False
        _renderer_crashed = False
        _renderer_crash_count = 0
        last_error = ""
        visible = True
        _on_render_process_terminated = (
            bm.SessionWindow._on_render_process_terminated
        )
        _schedule_renderer_recovery = bm.SessionWindow._schedule_renderer_recovery
        _recover_renderer = bm.SessionWindow._recover_renderer

        def __init__(self):
            self.page = FakePage()
            self._renderer_recovery_timer = FakeTimer()

        def current_url(self):
            return "https://gemini.google.com/app"

        def isVisible(self):
            return self.visible

    win = FakeWin()
    status = bm.QWebEnginePage.RenderProcessTerminationStatus
    crashed = status.CrashedTerminationStatus
    bm.SessionWindow._on_render_process_terminated(win, crashed, 133)
    assert win.last_error == "https://gemini.google.com/app"
    assert win._renderer_crashed is True
    assert win._renderer_recovery_timer.starts == [1000]

    # Таймер сработал: страница перезагружается, а не остаётся серой.
    win._renderer_recovery_timer.active = False
    assert win._recover_renderer() is True
    assert win.page.actions == [bm.QWebEnginePage.WebAction.Reload]
    assert win._renderer_crashed is False

    # Повторное падение до успешной загрузки увеличивает паузу.
    win._renderer_crashed = True
    bm.SessionWindow._on_render_process_terminated(win, crashed, 133)
    assert win._renderer_recovery_timer.starts == [1000, 2000]

    # Скрытое окно не перезагружается в фоне; флаг сохраняется до показа.
    win.visible = False
    win._renderer_recovery_timer.active = False
    assert win._recover_renderer() is False
    assert win._renderer_crashed is True
    assert len(win.page.actions) == 1


def test_hidden_renderer_crash_schedules_recovery_only_on_show():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeTimer:
        def __init__(self):
            self.active = False
            self.starts = []

        def isActive(self):
            return self.active

        def start(self, ms):
            self.active = True
            self.starts.append(ms)

        def stop(self):
            self.active = False

    class FakeWin:
        name = "work"
        private = False
        _closing = False
        _unloaded = False
        _renderer_crashed = False
        _renderer_crash_count = 0
        last_error = ""
        page = object()
        _on_render_process_terminated = (
            bm.SessionWindow._on_render_process_terminated
        )
        _schedule_renderer_recovery = bm.SessionWindow._schedule_renderer_recovery

        def __init__(self):
            self._renderer_recovery_timer = FakeTimer()

        def current_url(self):
            return "https://github.com/"

        def isVisible(self):
            return False

    win = FakeWin()
    status = bm.QWebEnginePage.RenderProcessTerminationStatus
    bm.SessionWindow._on_render_process_terminated(
        win, status.CrashedTerminationStatus, 133
    )
    assert win._renderer_crashed is True
    assert win._renderer_recovery_timer.starts == []

    # showEvent запланирует восстановление, когда окно снова покажут.
    assert win._schedule_renderer_recovery() is True
    assert win._renderer_recovery_timer.starts == [1000]


def test_normal_renderer_termination_does_not_trigger_recovery():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        name = "main"
        private = False
        _closing = False
        _unloaded = False
        _renderer_crashed = False
        _renderer_crash_count = 0
        last_error = "old"
        _on_render_process_terminated = (
            bm.SessionWindow._on_render_process_terminated
        )

        def current_url(self):
            return "https://example.com/"

        def isVisible(self):
            return True

    win = FakeWin()
    status = bm.QWebEnginePage.RenderProcessTerminationStatus
    bm.SessionWindow._on_render_process_terminated(
        win, status.NormalTerminationStatus, 0
    )
    assert win.last_error == "old"
    assert win._renderer_crashed is False


def test_successful_load_resets_renderer_crash_backoff(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    monkeypatch.setattr(bm, "_save_window_state", lambda *a, **k: None)

    class FakeTimer:
        def __init__(self):
            self.stops = 0

        def stop(self):
            self.stops += 1

    class FakeWin:
        name = "main"
        private = False
        _skip_record = False
        _traversal_pending = False
        last_error = "https://bad.example/"
        _renderer_crashed = True
        _renderer_crash_count = 3
        _on_load_finished = bm.SessionWindow._on_load_finished

        def __init__(self):
            self._renderer_recovery_timer = FakeTimer()

        def current_url(self):
            return "https://bad.example/"

        def _record_visit(self, url):
            pass

    win = FakeWin()
    bm.SessionWindow._on_load_finished(win, True)
    assert win.last_error == ""
    assert win._renderer_crashed is False
    assert win._renderer_crash_count == 0
    assert win._renderer_recovery_timer.stops == 1
