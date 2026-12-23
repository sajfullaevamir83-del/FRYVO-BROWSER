#!/usr/bin/env python3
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

"""Offscreen-проверка новых браузерных функций на настоящем QtWebEngine.

Проверяет цепочку CLI-команда -> IPC-обработчик -> SessionWindow:
  * закладки: /fka, /fkl, /fkg (реальный переход), /fkd, /fkc;
  * экспорт/импорт закладок: /fkx и /fki ходят через один JSON-файл;
  * скачивания: реальный downloadRequested -> папка загрузок и /fdl;
  * mute: /fm on, /fm (toggle), /fm off, статус Audio: muted, Ctrl+M;
  * stop: /ft реально обрывает медленную загрузку локального сервера;
  * hard reload: /f reload hard и Ctrl+Shift+R идут мимо HTTP-кеша;
  * минимальный расход ОЗУ: число процессов QtWebEngineProcess и окон
    не растёт, RSS демона после всех операций почти не меняется.

Запуск:
    QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
        venv/bin/python tests/offscreen_features.py
"""
import http.server
import json
import os
import stat
import sys
import tempfile
import threading
import time

_TMP = tempfile.mkdtemp(prefix="fryvo-features-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TMP, "data")
os.environ["XDG_STATE_HOME"] = os.path.join(_TMP, "state")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QEventLoop, QTimer  # noqa: E402
from PyQt6.QtGui import QShortcut  # noqa: E402

import fryvo.browser_manager as bm  # noqa: E402
from fryvo.core import command_parser as cp_module  # noqa: E402
from fryvo.core.command_parser import CommandParser  # noqa: E402
from fryvo.core.config import ConfigStore  # noqa: E402


# ---------- локальный HTTP-сервер для проверки ----------

class _State:
    def __init__(self):
        self.lock = threading.Lock()
        self.cache_count = 0
        self.cache_headers = []
        self.ad_hits = 0
        self.slow_started = threading.Event()


def _make_handler(state):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, body, headers=()):
            data = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            for key, value in headers:
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            try:
                if self.path == "/page":
                    self._send(
                        "<html><head><title>FRYVO Test Page</title></head>"
                        "<body><p>alpha bravo alpha</p></body></html>"
                    )
                elif self.path == "/adtest":
                    self._send(
                        "<html><head><title>Ad Test</title></head><body>"
                        "<script src=\"/ads/tracker.js\"></script>"
                        "ad test</body></html>"
                    )
                elif self.path == "/ads/tracker.js":
                    # Сюда запрос попасть не должен: его блокирует демон.
                    with state.lock:
                        state.ad_hits += 1
                    data = b"window.adLoaded = true;"
                    self.send_response(200)
                    self.send_header(
                        "Content-Type", "application/javascript"
                    )
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                elif self.path == "/bookmarked":
                    self._send(
                        "<html><head><title>Bookmarked Page</title></head>"
                        "<body>bookmark target</body></html>"
                    )
                elif self.path == "/cache":
                    with state.lock:
                        state.cache_count += 1
                        n = state.cache_count
                        state.cache_headers.append(
                            (
                                self.headers.get("Cache-Control", ""),
                                self.headers.get("Pragma", ""),
                            )
                        )
                    self._send(
                        f"<html><head><title>Cache v{n}</title></head>"
                        f"<body>response {n}</body></html>",
                        headers=[("Cache-Control", "max-age=3600")],
                    )
                elif self.path == "/file.bin":
                    # Отдаём бинарник как вложение: Chromium должен
                    # отдать его обработчику downloadRequested.
                    data = b"x" * 4096
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header(
                        "Content-Disposition",
                        'attachment; filename="payload.bin"',
                    )
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                elif self.path == "/slow":
                    state.slow_started.set()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", "5000")
                    self.end_headers()
                    for _ in range(30):  # 3 секунды, обрывается через /ft
                        time.sleep(0.1)
                    try:
                        self.wfile.write(b"x" * 5000)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                else:
                    self.send_error(404)
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


# ---------- вспомогательные функции ----------

class FakeSessions:
    def __init__(self, name):
        self.active_session = name
        self.private = set()
        self.sessions = [name]

    def is_private(self, name):
        return name in self.private


class FakeTerm:
    def __init__(self):
        self.lines = []
        self.confirm_questions = []

    def print(self, text):
        self.lines.append(text)

    def print_raw(self, text):
        self.lines.append(text)

    def confirm(self, question):
        # Offscreen-тест не читает stdin: подтверждаем удаление явно.
        self.confirm_questions.append(question)
        return True

    def output(self):
        return "\n".join(self.lines)


def run_and_wait_load(win, fn, timeout_ms=5000):
    loop = QEventLoop()
    result = {"finished": False}

    def on_finished(_ok):
        result["finished"] = True
        loop.quit()

    win.page.loadFinished.connect(on_finished)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)
    try:
        fn()
        if not result["finished"]:
            loop.exec()
    finally:
        timer.stop()
        try:
            win.page.loadFinished.disconnect(on_finished)
        except (TypeError, RuntimeError):
            pass
    assert result["finished"], "loadFinished timeout"


def wait_until(predicate, timeout_s=5.0, step=0.01):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        bm.app.processEvents()
        if predicate():
            return True
        time.sleep(step)
    bm.app.processEvents()
    return bool(predicate())


def _ppid(pid):
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            data = f.read()
        rparen = data.rfind(")")
        fields = data[rparen + 2:].split()
        return int(fields[1])
    except (OSError, ValueError, IndexError):
        return None


def _process_table():
    table = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        ppid = _ppid(pid)
        if ppid is not None:
            table.setdefault(ppid, []).append(pid)
    return table


def _descendants(root_pid):
    table = _process_table()
    result, stack = [], [root_pid]
    while stack:
        parent = stack.pop()
        for child in table.get(parent, []):
            result.append(child)
            stack.append(child)
    return result


def _cmdline(pid):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\x00", b" ").decode("utf-8", "replace")
    except OSError:
        return ""


def _renderer_count():
    return sum(
        1
        for pid in _descendants(os.getpid())
        if "QtWebEngineProcess" in _cmdline(pid)
    )


def _rss_kb(pid):
    try:
        with open(f"/proc/{pid}/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return 0


def main():
    state = _State()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(state))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    # CLI -> IPC: в offscreen-скрипте мы уже в главном потоке Qt, поэтому
    # send_ipc направляем прямо в handle_ipc_main_thread (тот же обработчик,
    # который вызывает IPCBridge из фонового потока сокета).
    cp_module.send_ipc = lambda request, timeout=2.0: bm.handle_ipc_main_thread(
        request
    )
    term = FakeTerm()
    parser = CommandParser(
        FakeSessions("features"),
        term,
        ConfigStore(os.path.join(_TMP, "config", "config.json")),
    )

    win = bm.create_window("features", restore=False)
    win.show()
    bm.app.processEvents()

    shortcuts = {
        shortcut.key().toString()
        for shortcut in win.findChildren(QShortcut)
    }
    for expected in ("F5", "Ctrl+R", "Alt+Left", "Alt+Right",
                     "Ctrl+Shift+R", "Ctrl+M"):
        assert expected in shortcuts, (expected, shortcuts)

    # 1. Обычная загрузка страницы через CLI.
    run_and_wait_load(win, lambda: parser.parse(f"/fg {base}/page"))
    assert win.current_url() == f"{base}/page", win.current_url()
    assert win.current_title() == "FRYVO Test Page", win.current_title()
    assert term.output()

    # 1b. Блокировщик рекламы: подресурс /ads/... не доходит до сервера.
    bm.adblock.set_enabled(True)
    blocked_before = bm.adblock.status()["blocked"]
    run_and_wait_load(win, lambda: parser.parse(f"/fg {base}/adtest"))
    assert win.current_title() == "Ad Test", win.current_title()
    assert state.ad_hits == 0, state.ad_hits
    assert bm.adblock.status()["blocked"] > blocked_before
    term.lines.clear()
    parser.parse("/fa status")
    assert "Ad blocking: on" in term.output(), term.output()

    # 1c. Индикатор ОЗУ: реальный RSS процесса в приглашении и /f ram.
    from fryvo.core.memory import MemoryMonitor

    parser.memory = MemoryMonitor(pid_provider=lambda: os.getpid())
    prompt = "".join(text for _style, text in parser.prompt_parts())
    assert "RAM " in prompt, prompt
    term.lines.clear()
    parser.parse("/f ram")
    assert "FRYVO RAM:" in term.output(), term.output()
    assert "process(es)" in term.output(), term.output()

    # Снимок памяти/процессов после старта рендерера — базовая точка.
    rss_before = _rss_kb(os.getpid())
    renderers_before = _renderer_count()
    windows_before = len(bm.windows)
    assert renderers_before >= 1, "QtWebEngineProcess не запущен"

    # 2. Закладки: файл, список, переход, удаление, очистка.
    term.lines.clear()
    parser.parse(f"/fka 127.0.0.1:{port}/bookmarked Saved From Test")
    assert "Added bookmark #1: Saved From Test — " in term.output(), term.output()
    bookmarks_file = os.path.join(
        _TMP, "data", "fryvo", "profiles", "default", "bookmarks.json"
    )
    assert os.path.exists(bookmarks_file)
    assert stat.S_IMODE(os.stat(bookmarks_file).st_mode) == 0o600
    stored = json.loads(open(bookmarks_file, encoding="utf-8").read())
    assert stored == [
        {"url": f"{base}/bookmarked", "title": "Saved From Test"}
    ], stored

    term.lines.clear()
    parser.parse("/fkl")
    assert "Bookmarks (1):" in term.output()
    assert "Saved From Test — " in term.output()

    ctx = parser.completion_context()
    assert ctx["bookmarks"] == [
        {"url": f"{base}/bookmarked", "title": "Saved From Test"}
    ], ctx["bookmarks"]

    term.lines.clear()
    run_and_wait_load(win, lambda: parser.parse("/fkg 1"))
    assert win.current_url() == f"{base}/bookmarked", win.current_url()
    assert win.current_title() == "Bookmarked Page", win.current_title()

    term.lines.clear()
    parser.parse("/fkd 1")
    assert "Deleted bookmark #1" in term.output()
    parser.parse("/fkc")
    assert "Cleared all bookmarks." in term.output()

    # Экспорт/импорт: файл совпадает с форматом bookmarks.json, поэтому
    # список переносится на другую машину (или в другой профиль) целиком.
    term.lines.clear()
    parser.parse(f"/fka 127.0.0.1:{port}/bookmarked Exported Title")
    export_file = os.path.join(_TMP, "marks.json")
    parser.parse(f"/fkx {export_file}")
    assert f"Exported 1 bookmark(s) to {export_file}" in term.output(), (
        term.output()
    )
    parser.parse("/fkc")
    term.lines.clear()
    parser.parse(f"/fki {export_file}")
    assert "1 added, 0 updated" in term.output(), term.output()
    parser.parse("/fkl")
    assert "Exported Title" in term.output(), term.output()
    parser.parse("/fkc")
    assert parser.bookmarks.entries() == [], parser.bookmarks.entries()

    # 3. Mute: реальный флаг QWebEnginePage + отображение в /fi.
    term.lines.clear()
    parser.parse("/fm on")
    assert win.page.isAudioMuted() is True
    assert "Audio muted." in term.output()
    term.lines.clear()
    parser.cmd_status()
    assert "Audio:     muted" in term.output(), term.output()

    parser.parse("/fm")  # toggle -> unmuted
    assert win.page.isAudioMuted() is False
    assert "Audio unmuted." in term.output()

    parser.parse("/f mute on")
    assert win.page.isAudioMuted() is True
    parser.parse("/fm off")
    assert win.page.isAudioMuted() is False

    term.lines.clear()
    parser.parse("/fm bogus")
    assert "Usage: /F MUTE" in term.output()

    # 4. Hard reload: сервер должен получить новый запрос с no-cache,
    #    а не отдать страницу из HTTP-кеша (max-age=3600).
    term.lines.clear()
    run_and_wait_load(win, lambda: parser.parse(f"/fg {base}/cache"))
    assert win.current_title() == "Cache v1", win.current_title()
    assert state.cache_count == 1

    term.lines.clear()
    run_and_wait_load(win, lambda: parser.parse("/f reload hard"))
    assert "Reloaded page (cache bypassed)." in term.output(), term.output()
    assert state.cache_count == 2, state.cache_count
    assert win.current_title() == "Cache v2", win.current_title()
    cache_control, pragma = state.cache_headers[1]
    assert "no-cache" in cache_control.lower() or "no-cache" in pragma.lower(), (
        state.cache_headers
    )

    run_and_wait_load(win, lambda: win.hard_reload())  # тот же путь, что Ctrl+Shift+R
    assert state.cache_count == 3, state.cache_count
    assert win.current_title() == "Cache v3", win.current_title()

    # 5. Stop: /ft обрывает реальную медленную загрузку.
    state.slow_started.clear()
    parser.parse(f"/fg {base}/slow")
    assert wait_until(lambda: state.slow_started.is_set(), 3.0), "slow не начался"
    assert wait_until(lambda: win.page.isLoading(), 2.0), "страница не грузится"

    term.lines.clear()
    parser.parse("/ft")
    assert "Stopped loading." in term.output(), term.output()
    assert wait_until(lambda: not win.page.isLoading(), 2.0), "загрузка не остановилась"
    # Даём Qt доставить loadFinished(false) остановленной загрузки, чтобы
    # следующий переход не принял его за результат новой страницы.
    time.sleep(0.15)
    bm.app.processEvents()

    # После остановки окно живо и снова нормально грузит страницы.
    run_and_wait_load(win, lambda: parser.parse(f"/fg {base}/page"))
    assert win.current_title() == "FRYVO Test Page"

    # 5b. Скачивание: файл уходит в папку загрузок и попадает в /FDL.
    downloads_dir = os.path.join(_TMP, "downloads")

    def _test_downloads_dir():
        os.makedirs(downloads_dir, exist_ok=True)
        return downloads_dir

    bm._downloads_dir = _test_downloads_dir  # не трогаем настоящий ~/Downloads
    downloads_file = os.path.join(
        _TMP, "data", "fryvo", "profiles", "default", "downloads.json"
    )

    def _download_finished():
        if not os.path.exists(downloads_file):
            return False
        with open(downloads_file, encoding="utf-8") as f:
            entries = json.load(f)
        return bool(entries) and entries[0]["state"] == "completed"

    term.lines.clear()
    parser.parse(f"/fg {base}/file.bin")
    assert wait_until(_download_finished, 15.0), "скачивание не завершилось"

    with open(downloads_file, encoding="utf-8") as f:
        entry = json.load(f)[0]
    assert entry["url"] == f"{base}/file.bin", entry
    assert entry["file"] == os.path.join(downloads_dir, "payload.bin"), entry
    assert os.path.exists(entry["file"]), entry
    assert os.path.getsize(entry["file"]) == 4096, entry

    term.lines.clear()
    parser.parse("/fdl")
    out = term.output()
    assert "1 total, newest first" in out, out
    assert "payload.bin" in out, out
    assert "4.0 KB" in out, out
    assert "✓" in out, out
    assert f"{base}/file.bin" in out, out

    # 6. Минимальный расход ОЗУ: никаких новых окон/процессов рендеринга,
    #    RSS демона после всех операций почти не изменился.
    bm.app.processEvents()
    time.sleep(0.2)
    bm.app.processEvents()
    renderers_after = _renderer_count()
    rss_after = _rss_kb(os.getpid())
    windows_after = len(bm.windows)
    rss_delta = rss_after - rss_before
    assert renderers_after == renderers_before, (
        renderers_before,
        renderers_after,
    )
    assert windows_after == windows_before == 1
    assert len(win.findChildren(bm.QWebEngineView)) == 1
    assert rss_delta < 32 * 1024, rss_delta  # меньше 32 МиБ на всё

    # 7. Спящие workspace: закрытое окно остаётся в списке, но страница
    #    выгружена (Discarded) и снова оживает при показе.
    sleep_win = bm.create_window("sleep-test", restore=False)
    sleep_win.show()
    run_and_wait_load(sleep_win, lambda: sleep_win.navigate(f"{base}/page"))
    assert sleep_win.isVisible() and not sleep_win.is_sleeping()
    low_ram = bm.low_ram_active()
    sleep_win.close()
    if low_ram:
        # Low-RAM режим: через 2 секунды страница и view уничтожаются целиком.
        assert wait_until(lambda: sleep_win._unloaded, 5.0), "страница не выгружена"
        assert sleep_win.page is None and sleep_win.view is None
    else:
        assert wait_until(lambda: sleep_win._page_discarded, 3.0), "страница не уснула"
        assert sleep_win.page.lifecycleState() == (
            bm.QWebEnginePage.LifecycleState.Discarded
        )
    assert sleep_win.is_sleeping()
    assert "sleep-test" in bm.windows, "workspace должен остаться после закрытия окна"

    infos = {
        s["name"]: s
        for s in bm.handle_ipc_main_thread({"action": "get_sessions_info"})[
            "sessions"
        ]
    }
    assert infos["sleep-test"]["has_window"] is True
    assert infos["sleep-test"]["sleeping"] is True

    sleep_win.show()
    assert wait_until(lambda: not sleep_win.is_sleeping(), 5.0), "страница не проснулась"
    if low_ram:
        assert sleep_win.page is not None
        assert wait_until(
            lambda: sleep_win.current_url().endswith("/page"), 5.0
        ), "URL не восстановился после low-RAM выгрузки"
    else:
        assert sleep_win.page.lifecycleState() == (
            bm.QWebEnginePage.LifecycleState.Active
        )
    sleep_win.close()
    if low_ram:
        assert wait_until(lambda: sleep_win._unloaded, 5.0)
    else:
        assert wait_until(lambda: sleep_win._page_discarded, 3.0)

    # 8. Закрытие приватного окна освобождает его профиль и стирает сессию;
    #    имя workspace остаётся у CLI и откроется заново с чистым профилем.
    priv = bm.create_window("private-sleep", private=True, restore=False)
    priv.show()
    run_and_wait_load(priv, lambda: priv.navigate(f"{base}/page"))
    assert "private-sleep" in bm.windows
    assert len(bm._private_profiles) == 1
    priv.close()
    assert wait_until(lambda: "private-sleep" not in bm.windows, 3.0)
    assert wait_until(lambda: len(bm._private_profiles) == 0, 3.0)

    # Созданный, но ещё не открытый workspace не держит окно/страницу.
    res = bm.handle_ipc_main_thread(
        {"action": "create_session", "session": "lazy-test", "private": False}
    )
    assert res == {"status": "ok"}
    assert "lazy-test" not in bm.windows

    server.shutdown()
    server.server_close()

    print(
        "features offscreen OK: "
        f"renderers {renderers_before}->{renderers_after}, "
        f"windows {windows_before}->{windows_after}, "
        f"daemon RSS delta {rss_delta:+d} KiB"
    )


if __name__ == "__main__":
    main()
