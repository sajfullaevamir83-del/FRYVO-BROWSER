import re
from forge.core.ipc import send_ipc

# Session names end up in filesystem paths (profile/cache dirs) on the
# browser_manager side, so keep them to a safe, boring charset.
_NAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')


class SessionManager:
    def __init__(self, config=None):
        self.config = config

        # Приватные рабочие пространства живут только в памяти:
        # в конфиг они не попадают и после выхода из FORGE исчезают.
        self.private = set()

        saved_sessions = None
        saved_active = None
        if config is not None:
            saved_sessions = config.data.get("sessions")
            saved_active = config.data.get("active_session")

        if saved_sessions:
            self.sessions = list(saved_sessions)
            if "main" not in self.sessions:
                self.sessions.insert(0, "main")
        else:
            self.sessions = ["main"]

        if saved_active in self.sessions:
            self.active_session = saved_active
        else:
            self.active_session = "main"

        # Последнее обычное (не приватное) пространство: в него возвращаемся
        # при закрытии приватного и его же запоминаем в конфиге.
        self._last_normal = self.active_session

        self._save()

    def is_private(self, name):
        return name in self.private

    def _save(self):
        if self.config is None:
            return
        self.config.data["sessions"] = [s for s in self.sessions if s not in self.private]
        active = self.active_session
        if active in self.private:
            active = self._last_normal
        self.config.data["active_session"] = active
        self.config.save()

    def create(self, name, term):
        # name приходит как "<имя>" или "<имя> PRIVATE"
        parts = (name or "").split()
        if not parts:
            return term.print("Missing argument: <name>")
        name, flags = parts[0], [p.upper() for p in parts[1:]]
        if any(flag != "PRIVATE" for flag in flags):
            return term.print("Usage: /F WORKSPACE CREATE <name> [PRIVATE]")
        private = "PRIVATE" in flags

        if not _NAME_RE.match(name):
            return term.print("Error: Workspace name may only contain letters, digits, '-' and '_'.")
        if name in self.sessions:
            return term.print(f"Error: Workspace '{name}' already exists.")

        res = send_ipc({"action": "create_session", "session": name, "private": private})
        if res.get("status") == "ok":
            self.sessions.append(name)
            if private:
                self.private.add(name)
            self._save()
            if private:
                term.print(
                    f"Created private workspace: {name}\n"
                    "It has its own cookies, keeps no history and is wiped when FORGE exits."
                )
            else:
                term.print(f"Created workspace: {name}")
        else:
            term.print(f"IPC Error: {res.get('msg')}")

    def create_private(self, name, term):
        name = (name or "").strip()
        if not name:
            n = 1
            while f"private{n}" in self.sessions:
                n += 1
            name = f"private{n}"
        self.create(f"{name} PRIVATE", term)

    def use(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        if name not in self.sessions:
            return term.print(f"Error: Workspace '{name}' not found.")

        res = send_ipc({"action": "use_session", "session": name})
        if res.get("status") == "ok":
            self.active_session = name
            if name not in self.private:
                self._last_normal = name
            self._save()
            term.print(f"Switched to workspace: {name}")
        else:
            term.print(f"IPC Error: {res.get('msg')}")

    def list_sessions(self, term):
        res = send_ipc({"action": "get_sessions_info"})
        if res.get("status") == "ok":
            term.print("Workspaces:\n")
            for s in res["sessions"]:
                active = "●" if s["name"] == self.active_session else " "
                tag = "  (private)" if s["name"] in self.private else ""
                term.print(f"{active} {s['name']:<12} {s['url']}{tag}")
        else:
            term.print(f"Failed to fetch workspace info: {res.get('msg')}")

    def close(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        if name not in self.sessions:
            return term.print(f"Error: Workspace '{name}' not found.")

        if name == self.active_session:
            if name not in self.private:
                return term.print("Error: Cannot close the active workspace.")
            # Закрываем активное приватное: сначала возвращаемся в обычное
            back = self._last_normal if self._last_normal in self.sessions else "main"
            res = send_ipc({"action": "use_session", "session": back})
            if res.get("status") != "ok":
                return term.print(f"IPC Error: {res.get('msg')}")
            self.active_session = back
            term.print(f"Switched to workspace: {back}")

        res = send_ipc({"action": "close_session", "session": name})
        if res.get("status") == "ok":
            was_private = name in self.private
            self.sessions.remove(name)
            self.private.discard(name)
            self._save()
            if was_private:
                term.print(f"Closed private workspace: {name} (everything in it is wiped)")
            else:
                term.print(f"Closed workspace: {name}")
        else:
            term.print(f"IPC Error: {res.get('msg')}")
