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
from types import SimpleNamespace

import pytest

from fryvo.core.lock import FileLock, LockHeldError


def test_lock_is_exclusive_and_releasable(tmp_path):
    path = tmp_path / "sub" / "daemon.lock"
    first = FileLock(path)
    second = FileLock(path)

    first.acquire(blocking=False)
    assert first.locked
    assert path.exists()
    assert str(os.getpid()) in path.read_text(encoding="utf-8")

    with pytest.raises(LockHeldError):
        second.acquire(blocking=False)
    assert not second.locked

    first.release()
    assert not first.locked
    second.acquire(blocking=False)
    assert second.locked
    second.release()


def test_lock_context_manager(tmp_path):
    path = tmp_path / "daemon.lock"
    with FileLock(path) as lock:
        assert lock.locked
        with pytest.raises(LockHeldError):
            FileLock(path).acquire(blocking=False)
    assert not lock.locked
    with FileLock(path) as again:
        assert again.locked


def test_main_acquires_and_releases_daemon_lock(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    events = []

    class FakeLock:
        def __init__(self, path):
            self.path = path

        def acquire(self, blocking=True):
            events.append(("acquire", blocking))

        def release(self):
            events.append("release")

    monkeypatch.setattr(bm, "FileLock", FakeLock)
    monkeypatch.setattr(bm, "daemon_lock_path", lambda: tmp_path / "daemon.lock")
    monkeypatch.setattr(bm, "setup_logging", lambda: None)
    monkeypatch.setattr(bm, "start_ipc_server", lambda handler: events.append("start"))
    monkeypatch.setattr(bm, "app", SimpleNamespace(exec=lambda: 0))

    with pytest.raises(SystemExit) as exc:
        bm.main()
    assert exc.value.code == 0
    assert events == [("acquire", False), "start", "release"]


def test_main_exits_if_daemon_lock_is_held(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class BusyLock:
        def __init__(self, path):
            self.path = path

        def acquire(self, blocking=True):
            raise LockHeldError("busy")

        def release(self):
            pass

    started = []
    monkeypatch.setattr(bm, "FileLock", BusyLock)
    monkeypatch.setattr(bm, "daemon_lock_path", lambda: tmp_path / "daemon.lock")
    monkeypatch.setattr(bm, "setup_logging", lambda: None)
    monkeypatch.setattr(bm, "start_ipc_server", lambda handler: started.append(True))

    with pytest.raises(SystemExit) as exc:
        bm.main()
    assert exc.value.code == 1
    assert started == []
