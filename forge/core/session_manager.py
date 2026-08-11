import re
from forge.core.ipc import send_ipc

# Session names end up in filesystem paths (profile/cache dirs) on the
# browser_manager side, so keep them to a safe, boring charset.
_NAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')


class SessionManager:
    def __init__(self):
        self.sessions = ["main"]
        self.active_session = "main"

    def create(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        if not _NAME_RE.match(name):
            return term.print("Error: Session name may only contain letters, digits, '-' and '_'.")
        if name in self.sessions:
            return term.print(f"Error: Session '{name}' already exists.")

        res = send_ipc({"action": "create_session", "session": name})
        if res.get("status") == "ok":
            self.sessions.append(name)
            term.print(f"Created session: {name}")
        else:
            term.print(f"IPC Error: {res.get('msg')}")

    def use(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        if name not in self.sessions:
            return term.print(f"Error: Session '{name}' not found.")

        res = send_ipc({"action": "use_session", "session": name})
        if res.get("status") == "ok":
            self.active_session = name
            term.print(f"Switched to session: {name}")
        else:
            term.print(f"IPC Error: {res.get('msg')}")

    def list_sessions(self, term):
        res = send_ipc({"action": "get_sessions_info"})
        if res.get("status") == "ok":
            term.print("Sessions:\n")
            for s in res["sessions"]:
                active = "●" if s["name"] == self.active_session else " "
                term.print(f"{active} {s['name']:<12} {s['url']}")
        else:
            term.print(f"Failed to fetch session info: {res.get('msg')}")

    def close(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        if name not in self.sessions:
            return term.print(f"Error: Session '{name}' not found.")
        if name == self.active_session:
            return term.print("Error: Cannot close active session.")

        res = send_ipc({"action": "close_session", "session": name})
        if res.get("status") == "ok":
            self.sessions.remove(name)
            term.print(f"Closed session: {name}")
        else:
            term.print(f"IPC Error: {res.get('msg')}")
