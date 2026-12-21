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

import socket
import os
import json
import threading

from fryvo.core.paths import socket_path

# Strictly local, user-specific socket path
SOCK_PATH = str(socket_path())
SOCK_DIR = os.path.dirname(SOCK_PATH)

# Клиент ждёт дольше, чем IPCBridge в демоне (5 c): если главный поток Qt
# завис, клиент должен получить от моста внятное "Timed out", а не
# собственный таймаут сокета без подробностей.
CLIENT_TIMEOUT = 10.0
# Сколько ждём запрос от одного клиента: зависшее соединение не должно
# держать остальные команды.
CONNECTION_TIMEOUT = 5.0
MAX_MESSAGE = 1024 * 1024  # 1 МиБ - защита от бесконечного чтения


def _recv_json(sock, limit=MAX_MESSAGE):
    """Читает одно JSON-сообщение до закрытия соединения.

    Длина сообщения заранее неизвестна, поэтому читаем, пока собеседник не
    закроет свою сторону (клиент после отправки делает shutdown(SHUT_WR),
    сервер закрывает соединение после ответа). Так длинные URL и запросы
    больше одного recv() не обрезаются.
    """
    chunks = []
    total = 0
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ValueError("IPC message too large")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        return None
    return json.loads(data.decode("utf-8"))


def send_ipc(request, timeout=CLIENT_TIMEOUT):
    """Client: Sends JSON to Browser Manager and waits for response."""
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(timeout)
    try:
        client.connect(SOCK_PATH)
        client.sendall(json.dumps(request).encode('utf-8'))
        client.shutdown(socket.SHUT_WR)
        response = _recv_json(client)
        if response is None:
            return {"status": "error", "msg": "Empty response from browser manager"}
        return response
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
    # Каталог и сокет доступны только текущему пользователю.
    os.makedirs(SOCK_DIR, mode=0o700, exist_ok=True)
    try:
        os.chmod(SOCK_DIR, 0o700)
    except OSError:
        pass
    if os.path.exists(SOCK_PATH):
        try:
            os.unlink(SOCK_PATH)
        except OSError:
            pass

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old_umask = os.umask(0o077)
    try:
        server.bind(SOCK_PATH)
    finally:
        os.umask(old_umask)
    try:
        os.chmod(SOCK_PATH, 0o600)
    except OSError:
        pass
    server.listen(5)

    def serve_connection(conn):
        try:
            # Каждое соединение обслуживается своим потоком и с таймаутом:
            # один молчащий клиент больше не блокирует все остальные команды.
            conn.settimeout(CONNECTION_TIMEOUT)
            request = _recv_json(conn)
            if request is not None:
                response = handler(request)
                conn.sendall(json.dumps(response).encode('utf-8'))
        except Exception as e:
            try:
                conn.sendall(json.dumps({"status": "error", "msg": str(e)}).encode('utf-8'))
            except Exception:
                pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def listen_loop():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                break
            threading.Thread(
                target=serve_connection, args=(conn,), daemon=True
            ).start()

    threading.Thread(target=listen_loop, daemon=True).start()
