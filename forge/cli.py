import sys
import os
import subprocess
import time
from forge.core.ipc import send_ipc, SOCK_PATH
from forge.core.command_parser import CommandParser
from forge.core.session_manager import SessionManager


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

    # Daemonize the browser manager
    subprocess.Popen(
        [sys.executable, "-m", "forge.browser_manager"],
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


class Terminal:
    def print(self, text):
        print(text)

    def read(self, prompt="forge> "):
        try:
            return input(prompt)
        except EOFError:
            return "/FORGE EXIT"


def main():
    term = Terminal()
    term.print("╭──────────────────────────────────────────────────────────────╮")
    term.print("│                         FORGE                                │")
    term.print("│                  Terminal Web Browser                        │")
    term.print("╰──────────────────────────────────────────────────────────────╯")
    term.print("\n Session: main\n Status:  Ready\n")

    if not ensure_browser_manager():
        term.print("Error: Failed to start Browser Manager Daemon. (Is PyQt6 installed?)")
        sys.exit(1)

    session_manager = SessionManager()
    parser = CommandParser(session_manager, term)

    while True:
        try:
            cmd = term.read()
            if not cmd:
                continue
            parser.parse(cmd)
        except KeyboardInterrupt:
            term.print("\nUse /FORGE EXIT to close cleanly.")
            send_ipc({"action": "exit"})
            break


if __name__ == "__main__":
    main()
