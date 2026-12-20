# FRYVO Browser Terminal Edition
# Copyright (C) 2026 FORGENYX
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

import socket
import os
import json
import threading

from fryvo.core.paths import socket_path

# Strictly local, user-specific socket path
SOCK_PATH = str(socket_path())
SOCK_DIR = os.path.dirname(SOCK_PATH)


def send_ipc(request, timeout=2.0):
    """Client: Sends JSON to Browser Manager and waits for response."""
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(SOCK_PATH)
        client.sendall(json.dumps(request).encode('utf-8'))
        response = client.recv(8192).decode('utf-8')
        return json.loads(response)
    except Exception as e:
        return {"status": "error", "msg": str(e)}
    finally:
        client.close()


def start_ipc_server(handler):
    """Server: Listens for CLI commands in a background thread.

    NOTE: `handler` is invoked from this background thread. If it touches
    non-thread-safe resources (e.g. Qt/QtWebEngine widgets), it is the
    handler's responsibility to marshal the call onto the correct thread
    and block until the result is ready (see browser_manager.IPCBridge).
    """
    os.makedirs(SOCK_DIR, exist_ok=True)
    if os.path.exists(SOCK_PATH):
        try:
            os.unlink(SOCK_PATH)
        except OSError:
            pass

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(SOCK_PATH)
    server.listen(5)

    def listen_loop():
        while True:
            conn = None
            try:
                conn, _ = server.accept()
                data = conn.recv(8192).decode('utf-8')
                if data:
                    request = json.loads(data)
                    response = handler(request)
                    conn.sendall(json.dumps(response).encode('utf-8'))
            except Exception as e:
                if conn:
                    try:
                        conn.sendall(json.dumps({"status": "error", "msg": str(e)}).encode('utf-8'))
                    except Exception:
                        pass
            finally:
                if conn:
                    conn.close()

    threading.Thread(target=listen_loop, daemon=True).start()
