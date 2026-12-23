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

import sys
import os
import getpass
import subprocess
import time
import atexit
from fryvo.core.ipc import send_ipc, SOCK_PATH
from fryvo.core.command_parser import CommandParser
from fryvo.core.session_manager import SessionManager
from fryvo.core.config import ConfigStore
from fryvo.core import colors, inputline
from fryvo.core.paths import (
    daemon_log_path,
    ensure_private_dir,
    harden_file,
    readline_history_path,
)
from fryvo.core.render import chromium_flags, gpu_enabled
from fryvo.core.lowram import env_for_launch

# Plain input() doesn't understand arrow-key escape sequences (←→↑↓) -
# only GNU Readline does. Importing it patches input() to support
# left/right cursor movement, backspace/delete, and up/down command
# history for free. History is also persisted across runs.
try:
    import readline

    _HISTORY_FILE = str(readline_history_path())
    ensure_private_dir(os.path.dirname(_HISTORY_FILE))
    try:
        # История команд может содержать личные запросы и URL: файл 0600.
        fd = os.open(_HISTORY_FILE, os.O_WRONLY | os.O_CREAT, 0o600)
        os.close(fd)
        harden_file(_HISTORY_FILE, 0o600)
    except OSError:
        pass
    try:
        readline.read_history_file(_HISTORY_FILE)
    except FileNotFoundError:
        pass
    readline.set_history_length(1000)
    atexit.register(readline.write_history_file, _HISTORY_FILE)
except ImportError:
    # Not available on some platforms (e.g. plain Windows) - arrow
    # keys/history simply won't work there, everything else still does.
    pass



def ensure_browser_manager():
    if os.path.exists(SOCK_PATH):
        try:
            res = send_ipc({"action": "ping"})
            if res.get("status") == "ok":
                return True
        except Exception:
            pass
        try:
            os.unlink(SOCK_PATH)
        except OSError:
            pass

    # По умолчанию - программный рендеринг (стабильность на гибридной
    # графике); FRYVO_GPU=1 включает аппаратный режим для машин, где
    # GPU-контекст QtWebEngine не ломается.
    env = os.environ.copy()
    low_ram, low_ram_env = env_for_launch(ConfigStore())
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = chromium_flags(low_ram=low_ram)
    # Демон читает это же решение: флаги и выгрузка страниц не разойдутся.
    env["FRYVO_LOW_RAM"] = low_ram_env
    if gpu_enabled():
        env.pop("LIBGL_ALWAYS_SOFTWARE", None)
    else:
        env["LIBGL_ALWAYS_SOFTWARE"] = "1"

    # Daemonize the browser manager
    subprocess.Popen(
        [sys.executable, "-m", "fryvo.browser_manager"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )

    for _ in range(20):
        if os.path.exists(SOCK_PATH):
            try:
                res = send_ipc({"action": "ping"})
                if res.get("status") == "ok":
                    return True
            except Exception:
                pass
        time.sleep(0.25)
    return False


def _daemon_log_tail(limit=8):
    """Последние строки лога демона - чтобы при сбое старта была причина."""
    try:
        with open(daemon_log_path(), encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()[-limit:]
    except OSError:
        return []


BANNER = [
    "╭──────────────────────────────────────────────────────────────╮",
    "│                         FRYVO                                │",
    "│                  Terminal Web Browser                        │",
    "╰──────────────────────────────────────────────────────────────╯",
]


class Terminal:
    # Читалка с подсветкой ввода (inputline.create_reader) или None
    reader = None

    def print(self, text):
        # Ошибки, ссылки, активное пространство и т.п. подсвечиваются сами
        print(colors.decorate(text))

    def print_raw(self, text):
        """Вывод без автоподсветки (текст уже раскрашен)."""
        print(text)

    def read(self, parser):
        try:
            if self.reader is not None:
                return self.reader(parser.prompt_parts())
            return input(parser.prompt())
        except EOFError:
            return "/F EXIT"

    def read_secret(self, prompt="Password: "):
        """Скрытый ввод секрета: без эха и без записи в историю CLI."""
        try:
            return getpass.getpass(prompt)
        except (EOFError, KeyboardInterrupt):
            return None

    def confirm(self, question):
        """Подтверждение опасного действия: только явное y/yes/да."""
        try:
            answer = input(f"{question} [y/N]: ")
        except (EOFError, KeyboardInterrupt):
            return False
        return answer.strip().lower() in ("y", "yes", "да", "д")


def main():
    term = Terminal()
    for line in BANNER:
        term.print_raw(colors.paint(line, "green"))

    if not ensure_browser_manager():
        term.print("Error: Failed to start Browser Manager Daemon. (Is PyQt6 installed?)")
        tail = _daemon_log_tail()
        if tail:
            term.print_raw(colors.paint(f"Last lines of {daemon_log_path()}:", "dim"))
            for line in tail:
                term.print_raw("  " + line)
        sys.exit(1)

    config = ConfigStore()
    session_manager = SessionManager(config)
    parser = CommandParser(session_manager, term, config)
    # Подсветка набираемой команды и Tab-дополнение; без prompt_toolkit
    # остаётся обычный input() с readline.
    term.reader = inputline.create_reader(
        lambda: parser.search_mode,
        completion_ctx=parser.completion_context,
    )
    term.print_raw(
        f"\n Session: {colors.paint(session_manager.active_session, 'cyan')}"
        f"\n Status:  {colors.paint('Ready', 'green')}\n"
    )

    while True:
        try:
            cmd = term.read(parser)
            if not cmd:
                continue
            parser.parse(cmd)
        except KeyboardInterrupt:
            # Выходим только из CLI: демон и открытые окна продолжают жить
            # (общий для всех терминалов; закрыть всё - /F EXIT).
            term.print("\nUse /F EXIT to close FRYVO.")
            break


if __name__ == "__main__":
    main()
