import sys
import os
import re
import threading
from PyQt6.QtWidgets import QApplication, QMainWindow
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
from forge.core.profile import ProfileStore
from PyQt6.QtCore import QUrl, Qt, QObject, pyqtSignal, QTimer
from forge.core.ipc import start_ipc_server

# Must match forge.core.session_manager's validation - session names end
# up in filesystem paths below, so keep them to a safe, boring charset.
_NAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')

# Must be set BEFORE QApplication is constructed, or QtWebEngine can
# crash/render incorrectly on some GPU drivers.
QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)


class SessionWindow(QMainWindow):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.setWindowTitle(f"FORGE - {name}")
        self.resize(1024, 768)

        # STRICT ISOLATION: Unique profile per session
        self.profile = QWebEngineProfile(name, self)
        lang_header = ProfileStore().accept_language()
        if lang_header:
            self.profile.setHttpAcceptLanguage(lang_header)
        path = os.path.expanduser(f"~/.local/state/forge/sessions/{name}")
        os.makedirs(path, exist_ok=True)
        self.profile.setCachePath(path)
        self.profile.setPersistentStoragePath(path)

        self.page = QWebEnginePage(self.profile, self)
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.setCentralWidget(self.view)

    def navigate(self, url):
        qurl = QUrl(url)
        if not qurl.scheme() and not url.startswith("about:"):
            qurl = QUrl("http://" + url)
        self.page.setUrl(qurl)
        self._grab_focus()

    def _grab_focus(self):
        """Force keyboard/mouse focus onto this window and its web view.

        Window managers often refuse to hand focus to a window that
        appears programmatically (not from a direct user click) - this
        is "focus-stealing prevention". A single activateWindow() call
        right after show() is frequently ignored, so we ask again a
        moment later, after the window manager has actually mapped
        the window.
        """
        self.show()
        self.raise_()
        self.activateWindow()
        self.view.setFocus(Qt.FocusReason.OtherFocusReason)
        QTimer.singleShot(150, self._reassert_focus)

    def _reassert_focus(self):
        self.raise_()
        self.activateWindow()
        self.view.setFocus(Qt.FocusReason.OtherFocusReason)

    def back(self):
        if self.page.history().canGoBack():
            self.page.triggerAction(QWebEnginePage.WebAction.Back)

    def forward(self):
        if self.page.history().canGoForward():
            self.page.triggerAction(QWebEnginePage.WebAction.Forward)

    def reload(self):
        self.page.triggerAction(QWebEnginePage.WebAction.Reload)

    def closeEvent(self, event):
        # Hide instead of destroying to preserve state if user clicks 'X'
        event.ignore()
        self.hide()


app = QApplication(sys.argv)
windows = {}


def create_window(name):
    if name not in windows:
        win = SessionWindow(name)
        windows[name] = win
    return windows[name]


# The default/always-present session. Created here, on the main thread,
# before the event loop starts - this one is not created lazily.
create_window("main")


def handle_ipc_main_thread(request):
    """The real IPC handler. Only ever called on the Qt main thread -
    this is where it's safe to touch windows/profiles/pages."""
    action = request.get("action")
    session = request.get("session", "main")

    if action != "ping" and not _NAME_RE.match(session):
        return {"status": "error", "msg": "Invalid session name"}

    if action == "ping":
        return {"status": "ok"}
    elif action == "create_session":
        create_window(session)
        return {"status": "ok"}
    elif action == "use_session":
        if session in windows:
            windows[session]._grab_focus()
            return {"status": "ok"}
        return {"status": "error", "msg": "Session not found"}
    elif action == "go":
        win = create_window(session)
        win.navigate(request.get("url", "about:blank"))
        return {"status": "ok"}
    elif action == "back":
        if session in windows:
            windows[session].back()
        return {"status": "ok"}
    elif action == "forward":
        if session in windows:
            windows[session].forward()
        return {"status": "ok"}
    elif action == "reload":
        if session in windows:
            windows[session].reload()
        return {"status": "ok"}
    elif action == "close_session":
        if session in windows:
            win = windows[session]
            win.hide()
            win.deleteLater()
            del windows[session]
        return {"status": "ok"}
    elif action == "get_sessions_info":
        info = []
        for name, win in windows.items():
            url = win.page.url().toString()
            if not url or url == "about:blank":
                url = "New Tab"
            info.append({"name": name, "url": url})
        return {"status": "ok", "sessions": info}
    elif action == "exit":
        for win in list(windows.values()):
            win.hide()
            win.deleteLater()
        windows.clear()
        # We ARE on the main thread here (dispatched via IPCBridge below),
        # so it's safe to quit directly.
        app.quit()
        return {"status": "ok"}

    return {"status": "error", "msg": "Unknown action"}


class IPCBridge(QObject):
    """Marshals IPC requests from the background socket thread (see
    forge.core.ipc.start_ipc_server) onto the Qt main thread.

    Qt/QtWebEngine objects are NOT thread-safe - windows, profiles and
    pages must only be created/touched on the thread running app.exec().
    This bridge lives on the main thread; emitting its signal from any
    other thread queues the call onto the main thread's event loop.
    """

    _request_ready = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        # Explicit QueuedConnection: guarantees _on_request runs on this
        # QObject's own thread (the main thread), never on the caller's.
        self._request_ready.connect(self._on_request, Qt.ConnectionType.QueuedConnection)

    def _on_request(self, job):
        try:
            job["result"] = handle_ipc_main_thread(job["request"])
        except Exception as e:
            job["result"] = {"status": "error", "msg": str(e)}
        finally:
            job["event"].set()

    def dispatch(self, request, timeout=5.0):
        """Called from the IPC background thread. Blocks until the main
        thread has processed the request, then returns its result."""
        job = {"request": request, "event": threading.Event(), "result": None}
        self._request_ready.emit(job)
        if not job["event"].wait(timeout=timeout):
            return {"status": "error", "msg": "Timed out waiting for browser main thread"}
        return job["result"]


bridge = IPCBridge()


def handle_ipc(request):
    """Entry point passed to start_ipc_server - runs on the IPC thread."""
    return bridge.dispatch(request)


def main():
    start_ipc_server(handle_ipc)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
