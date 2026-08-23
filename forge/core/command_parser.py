from forge.core.ipc import send_ipc
from forge.core.search_engines import SearchEngineManager


class CommandParser:
    # Однобуквенные сокращения верхнеуровневых команд.
    # Полные имена команд по-прежнему работают как раньше.
    TOP_ALIASES = {
        "G": "GO",
        "O": "OPEN",
        "S": "SEARCH",
        "B": "BACK",
        "F": "FORWARD",
        "R": "RELOAD",
        "E": "ENGINE",
        "I": "STATUS",  # I = info
        "H": "HELP",
        "V": "VERSION",
        "X": "EXIT",
    }

    SESSION_ALIASES = {
        "C": "CREATE",
        "L": "LIST",
        "U": "USE",
        "D": "CLOSE",  # D = delete/close
    }

    ENGINE_ALIASES = {
        "L": "LIST",
        "S": "SET",
        "A": "ADD",
        "D": "DEL",
    }

    def __init__(self, session_manager, terminal):
        self.sm = session_manager
        self.term = terminal
        self.engines = SearchEngineManager()

    def parse(self, raw_input):
        raw_input = raw_input.strip()
        if not raw_input:
            return

        # Авто-детект обычных URL
        if "." in raw_input and " " not in raw_input and not raw_input.startswith("/"):
            return self.cmd_go(raw_input)

        # Поддерживаем короткий префикс "/F" и полный "/FORGE" (для совместимости)
        upper_input = raw_input.upper()
        if upper_input.startswith("/FORGE "):
            prefix_len = 7
        elif upper_input.startswith("/F "):
            prefix_len = 3
        else:
            if raw_input.startswith("/"):
                self.term.print(
                    "Invalid command prefix.\n\nAll FORGE commands must begin with:\n\n"
                    "/F  (or /FORGE)\n\nExample:\n\n/F S minecraft"
                )
            else:
                self.term.print(f"Unknown command or invalid URL: {raw_input}")
            return

        parts = raw_input[prefix_len:].split(" ", 1)
        cmd_base = parts[0].upper()
        args = parts[1] if len(parts) > 1 else ""

        # Разворачиваем однобуквенное сокращение в полное имя
        cmd_base = self.TOP_ALIASES.get(cmd_base, cmd_base)

        cmd_full = cmd_base
        sub_args = args

        if cmd_base in ["SESSION", "ENGINE"]:
            sub_parts = args.split(" ", 1)
            if sub_parts and sub_parts[0]:
                sub_cmd = sub_parts[0].upper()
                alias_table = self.SESSION_ALIASES if cmd_base == "SESSION" else self.ENGINE_ALIASES
                sub_cmd = alias_table.get(sub_cmd, sub_cmd)
                sub_args = sub_parts[1] if len(sub_parts) > 1 else ""
                cmd_full = f"{cmd_base}_{sub_cmd}"

        # Роутинг команд
        if cmd_full == "GO" or cmd_full == "OPEN":
            self.cmd_go(sub_args)
        elif cmd_full == "SEARCH":
            self.cmd_search(sub_args)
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
        elif cmd_full == "ENGINE_LIST":
            self.engines.list_engines(self.term)
        elif cmd_full == "ENGINE_SET":
            self.engines.set_engine(sub_args, self.term)
        elif cmd_full == "ENGINE_ADD":
            self.engines.add_engine(sub_args, self.term)
        elif cmd_full == "ENGINE_DEL":
            self.engines.remove_engine(sub_args, self.term)
        elif cmd_full == "STATUS":
            self.cmd_status()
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
        self.cmd_go(self.engines.build_url(args))

    def send_nav(self, action):
        res = send_ipc({"action": action, "session": self.sm.active_session})
        if res.get("status") == "ok":
            if action == "back":
                self.term.print("Navigated back.")
            elif action == "forward":
                self.term.print("Navigated forward.")
            elif action == "reload":
                self.term.print("Reloaded page.")

    def cmd_status(self):
        active = self.sm.active_session
        url = "(unknown)"

        res = send_ipc({"action": "get_sessions_info"})
        if res.get("status") == "ok":
            for s in res.get("sessions", []):
                if s["name"] == active:
                    url = s.get("url", "(unknown)")
                    break
        else:
            url = f"(error: {res.get('msg')})"

        self.term.print(
            "FORGE STATUS\n\n"
            f"  Session: {active}\n"
            f"  URL:     {url}\n"
            f"  Engine:  {self.engines.current}"
        )

    def cmd_help(self):
        self.term.print("""FORGE COMMANDS  (prefix: /F, or /FORGE)
Short letter shown in [brackets] can replace the full word.

Navigation
  /F GO[G] <url>
  /F SEARCH[S] <query>       (uses current default search engine)
  /F BACK[B]
  /F FORWARD[F]
  /F RELOAD[R]

Search engines
  /F ENGINE[E] LIST[L]
  /F ENGINE[E] SET[S] <name>          e.g. /F E S ddg
  /F ENGINE[E] ADD[A] <name> <url>    url must contain {q}
  /F ENGINE[E] DEL[D] <name>

Sessions
  /F SESSION CREATE[C] <name>
  /F SESSION LIST[L]
  /F SESSION USE[U] <name>
  /F SESSION CLOSE[D] <name>

System
  /F STATUS[I]
  /F HELP[H]
  /F VERSION[V]
  /F EXIT[X]""")
