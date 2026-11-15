import re
from forge.core.ipc import send_ipc

# Session names end up in filesystem paths (profile/cache dirs) on the
# browser_manager side, so keep them to a safe, boring charset.
_NAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')


class SessionManager:
    def __init__(self, config=None):
        self.config = config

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

        self._save()

    def _save(self):
        if self.config is None:
            return
        self.config.data["sessions"] = self.sessions
        self.config.data["active_session"] = self.active_session
        self.config.save()

    def create(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        if not _NAME_RE.match(name):
            return term.print("Error: Workspace name may only contain letters, digits, '-' and '_'.")
        if name in self.sessions:
            return term.print(f"Error: Workspace '{name}' already exists.")

        res = send_ipc({"action": "create_session", "session": name})
        if res.get("status") == "ok":
            self.sessions.append(name)
            self._save()
            term.print(f"Created workspace: {name}")
        else:
            term.print(f"IPC Error: {res.get('msg')}")

    def use(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        if name not in self.sessions:
            return term.print(f"Error: Workspace '{name}' not found.")

        res = send_ipc({"action": "use_session", "session": name})
        if res.get("status") == "ok":
            self.active_session = name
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
                term.print(f"{active} {s['name']:<12} {s['url']}")
        else:
            term.print(f"Failed to fetch workspace info: {res.get('msg')}")

    def close(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        if name not in self.sessions:
            return term.print(f"Error: Workspace '{name}' not found.")
        if name == self.active_session:
            return term.print("Error: Cannot close the active workspace.")

        res = send_ipc({"action": "close_session", "session": name})
        if res.get("status") == "ok":
            self.sessions.remove(name)
            self._save()
            term.print(f"Closed workspace: {name}")
        else:
            term.print(f"IPC Error: {res.get('msg')}")
