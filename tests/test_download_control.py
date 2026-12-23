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
from fryvo.core.downloads import DownloadManager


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
    sessions = ["main"]

    def is_private(self, name):
        return False


def make_parser(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    term = FakeTerm()
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    parser = CommandParser(FakeSessions(), term, config)
    parser.downloads = DownloadManager(str(tmp_path / "downloads.json"))
    return parser, term


def test_ordered_entry_at_and_latest_active(tmp_path):
    mgr = DownloadManager(str(tmp_path / "downloads.json"))
    assert mgr.entry_at(1) is None
    assert mgr.latest_active() is None
    mgr.record("https://a.example/a.zip", "/tmp/a.zip")
    mgr.record("https://b.example/b.zip", "/tmp/b.zip")
    mgr.update("/tmp/b.zip", "completed")
    assert [e["file"] for e in mgr.ordered_entries()] == [
        "/tmp/b.zip", "/tmp/a.zip"
    ]
    assert mgr.entry_at(1)["file"] == "/tmp/b.zip"
    assert mgr.entry_at(2)["file"] == "/tmp/a.zip"
    assert mgr.entry_at(0) is None
    assert mgr.entry_at("x") is None
    assert mgr.entry_at(99) is None
    assert mgr.latest_active()["file"] == "/tmp/a.zip"


def test_cancel_command_uses_ipc_and_numbers(tmp_path, monkeypatch):
    parser, term = make_parser(tmp_path, monkeypatch)
    parser.downloads.record("https://a.example/a.zip", "/tmp/a.zip")
    parser.downloads.record("https://b.example/b.zip", "/tmp/b.zip")
    parser.downloads.update("/tmp/b.zip", "completed")
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        if request.get("action") == "cancel_download":
            return {"status": "ok", "canceled": True}
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    parser.parse("/fdl cancel")
    assert calls[-1]["path"] == "/tmp/a.zip"
    assert "Cancelled download" in term.output()

    parser.parse("/fdl c 1")
    assert calls[-1]["path"] == "/tmp/b.zip"
    term.lines.clear()
    monkeypatch.setattr(
        cp_module, "send_ipc",
        lambda req, timeout=2.0: {"status": "ok", "canceled": False},
    )
    parser.parse("/fdl c 1")
    assert "is not active" in term.output()
    parser.parse("/fdl c 99")
    assert "No download #99" in term.output()


def test_open_and_retry_commands(tmp_path, monkeypatch):
    parser, term = make_parser(tmp_path, monkeypatch)
    file_path = tmp_path / "file.zip"
    file_path.write_bytes(b"abc")
    parser.downloads.record("https://a.example/file.zip", str(file_path))

    opened = []

    def fake_open(path, folder=False):
        opened.append((path, folder))
        return str(path)

    monkeypatch.setattr(parser.downloads, "open_file", fake_open)
    parser.parse("/fdl open")
    assert opened[-1] == (str(file_path), False)
    assert "Opened:" in term.output()

    parser.parse("/fdl o 1 folder")
    assert opened[-1] == (str(file_path), True)

    term.lines.clear()
    parser.parse("/fdl open 1 2")  # лишний аргумент
    assert "Usage: /F DOWNLOAD OPEN" in term.output()

    calls = []
    monkeypatch.setattr(
        cp_module, "send_ipc",
        lambda request, timeout=2.0: calls.append(request) or {"status": "ok"},
    )
    parser.parse("/fdl retry 1")
    assert calls[-1]["action"] == "go"
    assert calls[-1]["url"] == "https://a.example/file.zip"
    assert calls[-1]["record"] is False


def test_open_file_uses_system_opener(tmp_path, monkeypatch):
    target = tmp_path / "doc.pdf"
    target.write_bytes(b"x")
    calls = []

    class FakePopen:
        def __init__(self, command, **kwargs):
            calls.append((command, kwargs))

    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else None)
    monkeypatch.setattr("subprocess.Popen", FakePopen)
    assert DownloadManager.open_file(str(target)) == str(target)
    command, kwargs = calls[-1]
    assert command == ["/usr/bin/xdg-open", str(target)]
    assert kwargs["start_new_session"] is True

    with pytest.raises(FileNotFoundError):
        DownloadManager.open_file(str(tmp_path / "missing"))
    with pytest.raises(OSError):
        DownloadManager.open_file("", folder=False)


def test_daemon_cancel_download_dispatch(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    canceled = []

    class FakeDownload:
        def cancel(self):
            canceled.append(True)

    monkeypatch.setattr(bm, "_active_downloads", {})
    bm._active_downloads[id(FakeDownload())] = {
        "download": FakeDownload(),
        "path": "/tmp/a.zip",
        "url": "https://a.example/a.zip",
    }
    res = bm.handle_ipc_main_thread({
        "action": "cancel_download",
        "path": "/tmp/a.zip",
    })
    assert res == {"status": "ok", "canceled": True}
    assert len(canceled) == 1
    assert bm.handle_ipc_main_thread({
        "action": "cancel_download",
        "path": "/tmp/missing.zip",
    }) == {"status": "ok", "canceled": False}
    assert bm.handle_ipc_main_thread({"action": "cancel_download"})["status"] == "error"
    assert bm.handle_ipc_main_thread({
        "action": "cancel_download", "path": 5
    })["status"] == "error"
