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

import json
import os
import socket
import stat
import time

import pytest

from fryvo.core import ipc


def wait_for_server():
    for _ in range(100):
        if ipc.send_ipc({"action": "ping"}).get("status") == "ok":
            return
        time.sleep(0.02)
    raise AssertionError("IPC server did not start")


@pytest.fixture
def server(tmp_path, monkeypatch):
    def handler(request):
        action = request.get("action")
        if action == "echo":
            return {"status": "ok", "value": request.get("value")}
        if action == "boom":
            raise RuntimeError("boom")
        if action == "ping":
            return {"status": "ok"}
        return {"status": "error", "msg": "unknown"}

    sock_dir = tmp_path / "state"
    monkeypatch.setattr(ipc, "SOCK_DIR", str(sock_dir))
    monkeypatch.setattr(ipc, "SOCK_PATH", str(sock_dir / "fryvo.sock"))
    ipc.start_ipc_server(handler)
    wait_for_server()
    return ipc.SOCK_PATH


def test_large_request_and_response_are_not_truncated(server):
    payload = "x" * 20000
    res = ipc.send_ipc({"action": "echo", "value": payload})
    assert res == {"status": "ok", "value": payload}


def test_socket_and_dir_permissions(server):
    sock_path = server
    sock_dir = os.path.dirname(sock_path)
    assert stat.S_IMODE(os.stat(sock_path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(sock_dir).st_mode) == 0o700


def test_handler_exception_returns_error_and_server_survives(server):
    res = ipc.send_ipc({"action": "boom"})
    assert res["status"] == "error"
    assert "boom" in res["msg"]
    assert ipc.send_ipc({"action": "ping"}) == {"status": "ok"}


def test_stuck_client_does_not_block_other_requests(server):
    stuck = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    stuck.settimeout(2)
    try:
        stuck.connect(server)
        # Клиент подключился, но ничего не прислал и не закрылся.
        started = time.monotonic()
        res = ipc.send_ipc({"action": "ping"})
        assert res == {"status": "ok"}
        assert time.monotonic() - started < 1.0
    finally:
        stuck.close()


def test_client_timeout_is_longer_than_bridge_timeout():
    assert ipc.CLIENT_TIMEOUT > 5.0


def test_missing_server_returns_error(tmp_path, monkeypatch):
    monkeypatch.setattr(ipc, "SOCK_PATH", str(tmp_path / "nope.sock"))
    res = ipc.send_ipc({"action": "ping"}, timeout=0.2)
    assert res["status"] == "error"
    assert "msg" in res


def test_recv_json_handles_split_and_limits():
    a, b = socket.socketpair()
    try:
        b.sendall(json.dumps({"k": "v"}).encode("utf-8"))
        b.shutdown(socket.SHUT_WR)
        assert ipc._recv_json(a) == {"k": "v"}
    finally:
        a.close()
        b.close()

    a, b = socket.socketpair()
    try:
        b.sendall(b"[" + b"1," * 50 + b"1]")
        b.shutdown(socket.SHUT_WR)
        with pytest.raises(ValueError):
            ipc._recv_json(a, limit=10)
    finally:
        a.close()
        b.close()
