from urllib.parse import quote
from forge.core.ipc import send_ipc


class CommandParser:
    def __init__(self, session_manager, terminal):
        self.sm = session_manager
        self.term = terminal

    def parse(self, raw_input):
        raw_input = raw_input.strip()
        if not raw_input:
            return

        # Авто-детект обычных URL
        if "." in raw_input and " " not in raw_input and not raw_input.startswith("/"):
            return self.cmd_go(raw_input)

        if not raw_input.upper().startswith("/FORGE "):
            if raw_input.startswith("/"):
                self.term.print("Invalid command prefix.\n\nAll FORGE commands must begin with:\n\n/FORGE\n\nExample:\n\n/FORGE SEARCH minecraft")
            else:
                self.term.print(f"Unknown command or invalid URL: {raw_input}")
            return

        parts = raw_input[7:].split(" ", 1)
        cmd_base = parts[0].upper()
        args = parts[1] if len(parts) > 1 else ""

        cmd_full = cmd_base
        sub_args = args

        if cmd_base in ["SESSION", "THEME"]:
            sub_parts = args.split(" ", 1)
            if sub_parts:
                sub_cmd = sub_parts[0].upper()
                sub_args = sub_parts[1] if len(sub_parts) > 1 else ""
                cmd_full = f"{cmd_base}_{sub_cmd}"

        # Роутинг команд
        if cmd_full == "GO" or cmd_full == "OPEN":
            self.cmd_go(sub_args)
        elif cmd_full == "SEARCH":
            self.cmd_search(sub_args)
        elif cmd_full == "GOOGLE":
            self.cmd_google(sub_args)
        elif cmd_full in ["BACK", "FORWARD", "RELOAD"]:
            self.send_nav(cmd_full.lower())
        elif cmd_full == "SESSION_CREATE":
            self.sm.create(sub_args, self.term)
        elif cmd_full == "SESSION_LIST":
            self.sm.list_sessions(self.term)
        elif cmd_full == "SESSION_USE":
            self.sm.use(sub_args, self.term)
        elif cmd_full == "SESSION_CLOSE":
            self.sm.close(sub_args, self.term)
        elif cmd_full == "HELP":
            self.cmd_help()
        elif cmd_full == "VERSION":
            self.term.print("FORGE Browser v0.0.1-alpha")
        elif cmd_full == "EXIT":
            self.term.print("Exiting FORGE...")
            send_ipc({"action": "exit"})
            import sys
            sys.exit(0)
        else:
            self.term.print(f"Unknown FORGE command: {cmd_base}")

    def cmd_go(self, args):
        if not args:
            return self.term.print("Missing argument: <url>")
        res = send_ipc({"action": "go", "session": self.sm.active_session, "url": args})
        if res.get("status") == "ok":
            self.term.print("Opening browser window...")
        else:
            self.term.print(f"Browser Error: {res.get('msg')}")

    def cmd_search(self, args):
        if not args:
            return self.term.print("Missing argument: <query>")
        self.cmd_go(f"https://duckduckgo.com/?q={quote(args)}")

    def cmd_google(self, args):
        if not args:
            return self.term.print("Missing argument: <query>")
        self.cmd_go(f"https://www.google.com/search?q={quote(args)}")

    def send_nav(self, action):
        res = send_ipc({"action": action, "session": self.sm.active_session})
        if res.get("status") == "ok":
            if action == "back":
                self.term.print("Navigated back.")
            elif action == "forward":
                self.term.print("Navigated forward.")
            elif action == "reload":
                self.term.print("Reloaded page.")

    def cmd_help(self):
        self.term.print("""FORGE COMMANDS

Navigation
  /FORGE GO <url>
  /FORGE SEARCH <query>
  /FORGE GOOGLE <query>
  /FORGE BACK
  /FORGE FORWARD
  /FORGE RELOAD

Sessions
  /FORGE SESSION CREATE <name>
  /FORGE SESSION LIST
  /FORGE SESSION USE <name>
  /FORGE SESSION CLOSE <name>

System
  /FORGE HELP
  /FORGE VERSION
  /FORGE EXIT""")
