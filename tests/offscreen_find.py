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

"""Offscreen-проверка поиска по странице (QtWebEngine).

Запуск:
    QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
        venv/bin/python tests/offscreen_find.py
"""
import os
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="fryvo-find-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
# Не пишем состояние воркспейса в настоящий ~/.local/state/fryvo.
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TMP, "data")
os.environ["XDG_STATE_HOME"] = os.path.join(_TMP, "state")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QEventLoop, QTimer  # noqa: E402

import fryvo.browser_manager as bm  # noqa: E402


def wait_load(page, timeout_ms=5000):
    loop = QEventLoop()
    page.loadFinished.connect(loop.quit)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()


def main():
    win = bm.SessionWindow("find-check")
    bm.windows["find-check"] = win
    win.show()
    bm.app.processEvents()

    loop = QEventLoop()
    win.page.loadFinished.connect(loop.quit)
    QTimer.singleShot(5000, loop.quit)
    win.page.setHtml("<html><body><p>one two one three one</p></body></html>")
    loop.exec()
    bm.app.processEvents()

    res = bm.handle_ipc_main_thread(
        {"action": "find", "session": "find-check", "text": "one"}
    )
    assert res == {"status": "ok", "matches": 3, "active": 1}, res

    res = bm.handle_ipc_main_thread(
        {"action": "find", "session": "find-check", "next": True}
    )
    assert res == {"status": "ok", "matches": 3, "active": 2}, res

    res = bm.handle_ipc_main_thread(
        {"action": "find", "session": "find-check", "prev": True}
    )
    assert res == {"status": "ok", "matches": 3, "active": 1}, res

    res = bm.handle_ipc_main_thread(
        {"action": "find", "session": "find-check", "text": "zzz"}
    )
    assert res == {"status": "ok", "matches": 0, "active": 0}, res

    res = bm.handle_ipc_main_thread(
        {"action": "find", "session": "find-check", "clear": True}
    )
    assert res == {"status": "ok", "matches": 0, "active": 0}, res

    res = bm.handle_ipc_main_thread(
        {"action": "find", "session": "find-check", "next": True}
    )
    assert res["status"] == "error", res

    res = bm.handle_ipc_main_thread(
        {"action": "find", "session": "missing", "text": "one"}
    )
    assert res["status"] == "error", res

    print("find offscreen OK")


if __name__ == "__main__":
    main()
