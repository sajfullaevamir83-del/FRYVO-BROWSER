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

"""Offscreen-проверка масштаба страницы (zoomFactor и IPC zoom).

Запуск:
    QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
        venv/bin/python tests/offscreen_zoom.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtGui import QShortcut  # noqa: E402

import fryvo.browser_manager as bm  # noqa: E402


def approx(a, b):
    return abs(a - b) < 1e-9


def main():
    win = bm.SessionWindow("zoom-check")
    bm.windows["zoom-check"] = win
    win.show()
    bm.app.processEvents()

    assert approx(win.view.zoomFactor(), 1.0)
    assert win.zoom_percent() == 100

    win.zoom_in()
    assert approx(win.view.zoomFactor(), 1.1)
    win.zoom_out()
    assert approx(win.view.zoomFactor(), 1.0)

    for _ in range(50):
        win.zoom_in()
    assert approx(win.view.zoomFactor(), 5.0)
    for _ in range(100):
        win.zoom_out()
    assert approx(win.view.zoomFactor(), 0.25)

    win.zoom_reset()
    assert approx(win.view.zoomFactor(), 1.0)

    win.zoom_to_percent(150)
    assert approx(win.view.zoomFactor(), 1.5)
    win.zoom_to_percent(1000)
    assert approx(win.view.zoomFactor(), 5.0)
    win.zoom_to_percent(1)
    assert approx(win.view.zoomFactor(), 0.25)
    win.zoom_reset()

    res = bm.handle_ipc_main_thread(
        {"action": "zoom", "session": "zoom-check", "mode": "in"}
    )
    assert res["status"] == "ok" and res["percent"] == 110, res
    res = bm.handle_ipc_main_thread(
        {"action": "zoom", "session": "zoom-check", "mode": "out"}
    )
    assert res["status"] == "ok" and approx(res["factor"], 1.0), res
    res = bm.handle_ipc_main_thread(
        {"action": "zoom", "session": "zoom-check", "mode": "percent", "percent": 175}
    )
    assert res == {"status": "ok", "factor": 1.75, "percent": 175}, res
    res = bm.handle_ipc_main_thread(
        {"action": "zoom", "session": "zoom-check", "mode": "reset"}
    )
    assert res == {"status": "ok", "factor": 1.0, "percent": 100}, res

    res = bm.handle_ipc_main_thread({"action": "get_sessions_info"})
    info = {s["name"]: s for s in res["sessions"]}["zoom-check"]
    assert info["zoom"] == 100, info

    res = bm.handle_ipc_main_thread(
        {"action": "zoom", "session": "missing", "mode": "in"}
    )
    assert res["status"] == "error", res

    keys = {shortcut.key().toString() for shortcut in win.findChildren(QShortcut)}
    for expected in ("Ctrl++", "Ctrl+-", "Ctrl+0"):
        assert expected in keys, (expected, keys)

    print("zoom offscreen OK")


if __name__ == "__main__":
    main()
