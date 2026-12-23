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

import contextlib
import re
from fryvo.core.ipc import send_ipc

# Session names end up in filesystem paths (profile/cache dirs) on the
# browser_manager side, so keep them to a safe, boring charset.
_NAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')


class SessionManager:
    def __init__(self, config=None):
        self.config = config

        # Приватные рабочие пространства живут только в памяти:
        # в конфиг они не попадают и после выхода из FRYVO исчезают.
        self.private = set()

        saved_sessions = None
        saved_active = None
        if config is not None:
            saved_sessions = config.data.get("sessions")
            saved_active = config.data.get("active_session")

        # main больше не обязателен: его, как и любое пространство, можно
        # закрыть. Если пространств нет совсем, заводим main заново.
        sessions = []
        if isinstance(saved_sessions, list):
            for name in saved_sessions:
                if (
                    isinstance(name, str)
                    and _NAME_RE.match(name)
                    and name not in sessions
                ):
                    sessions.append(name)
        self.sessions = sessions or ["main"]

        if isinstance(saved_active, str) and saved_active in self.sessions:
            self.active_session = saved_active
        else:
            # Активное пространство обязано существовать в списке: иначе
            # /fg открыл бы окно с именем, которого нет в конфиге.
            self.active_session = self.sessions[0]

        # Последнее обычное (не приватное) пространство: в него возвращаемся
        # при закрытии приватного и его же запоминаем в конфиге.
        self._last_normal = self.active_session

        self._save()

    def is_private(self, name):
        return name in self.private

    def _transaction(self):
        if self.config is None:
            return contextlib.nullcontext()
        return self.config.transaction()

    def _sync_from_config(self):
        """Подтянуть пространства, сохранённые другим терминалом."""
        if self.config is None:
            return
        saved = self.config.data.get("sessions")
        disk = []
        if isinstance(saved, list):
            for name in saved:
                if (
                    isinstance(name, str)
                    and _NAME_RE.match(name)
                    and name not in disk
                ):
                    disk.append(name)

        merged = list(disk)
        for name in self.sessions:
            if name in self.private and name not in merged:
                merged.append(name)
        if not merged:
            merged = ["main"]
        self.sessions = merged

        saved_active = self.config.data.get("active_session")
        if self.active_session not in merged:
            if saved_active in merged and saved_active not in self.private:
                self.active_session = saved_active
            elif self._last_normal in merged:
                self.active_session = self._last_normal
            else:
                self.active_session = next(
                    (s for s in merged if s not in self.private), merged[0]
                )

        if self._last_normal not in self.sessions or self._last_normal in self.private:
            normal = [s for s in self.sessions if s not in self.private]
            self._last_normal = normal[0]
        if self.active_session not in self.private:
            self._last_normal = self.active_session

    def _write_to_config(self):
        if self.config is None:
            return
        self.config.data["sessions"] = [s for s in self.sessions if s not in self.private]
        active = self.active_session
        if active in self.private:
            active = self._last_normal
        self.config.data["active_session"] = active

    def _save(self):
        if self.config is None:
            return
        self._write_to_config()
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

        with self._transaction():
            self._sync_from_config()
            if name in self.sessions:
                return term.print(f"Error: Workspace '{name}' already exists.")

            res = send_ipc({"action": "create_session", "session": name, "private": private})
            if res.get("status") == "ok":
                self.sessions.append(name)
                if private:
                    self.private.add(name)
                self._write_to_config()
                if private:
                    term.print(
                        f"Created private workspace: {name}\n"
                        "It has its own cookies, keeps no history and is wiped when FRYVO exits."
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
        with self._transaction():
            self._sync_from_config()
            if name not in self.sessions:
                return term.print(f"Error: Workspace '{name}' not found.")

            res = send_ipc({
                "action": "use_session",
                "session": name,
                "private": name in self.private,
            })
            if res.get("status") == "ok":
                self.active_session = name
                if name not in self.private:
                    self._last_normal = name
                self._write_to_config()
                term.print(f"Switched to workspace: {name}")
            else:
                term.print(f"IPC Error: {res.get('msg')}")

    def list_sessions(self, term):
        with self._transaction():
            self._sync_from_config()
        res = send_ipc({"action": "get_sessions_info"})
        if res.get("status") == "ok":
            infos = {s["name"]: s for s in res["sessions"]}
            term.print("Workspaces:\n")
            for name in self.sessions:
                active = "●" if name == self.active_session else " "
                tag = "  (private)" if name in self.private else ""
                info = infos.get(name, {})
                url = info.get("url", "New Tab")
                title = info.get("title") or ""
                # Заголовок страницы читается лучше, чем голый URL.
                label = f"{title} — {url}" if title and url != "New Tab" else url
                if not info or info.get("has_window") is False:
                    state = "  (not open)"
                elif info.get("sleeping"):
                    state = "  (sleeping)"
                else:
                    state = ""
                term.print(f"{active} {name:<12} {label}{tag}{state}")
        else:
            term.print(f"Failed to fetch workspace info: {res.get('msg')}")

    def _pick_next(self, closing):
        """Куда перейти, когда закрывают активное пространство."""
        others = [s for s in self.sessions if s != closing]
        if not others:
            return None
        if self._last_normal in others:
            return self._last_normal
        for s in others:
            if s not in self.private:
                return s
        return others[0]

    def sleep(self, name, term):
        """Закрыть окно workspace, не удаляя его из списка и конфига.

        Отличие от close(): пространство остаётся в /fwl, его сохранённые
        URL/масштаб/звук не стираются, приватная сессия не уничтожается.
        Активное пространство переключается на другое, если оно есть.
        """
        if not name:
            return term.print("Missing argument: <name>")
        with self._transaction():
            self._sync_from_config()
            if name not in self.sessions:
                return term.print(f"Error: Workspace '{name}' not found.")

            was_active = name == self.active_session
            target = None
            if was_active:
                target = self._pick_next(name)
                if target is not None:
                    res = send_ipc({
                        "action": "use_session",
                        "session": target,
                        "private": target in self.private,
                    })
                    if res.get("status") != "ok":
                        return term.print(f"IPC Error: {res.get('msg')}")

            res = send_ipc({"action": "sleep_session", "session": name})
            if res.get("status") != "ok":
                return term.print(f"IPC Error: {res.get('msg')}")

            if was_active and target is not None:
                self.active_session = target
                if target not in self.private:
                    self._last_normal = target
            if self._last_normal not in self.sessions or self._last_normal in self.private:
                normal = [s for s in self.sessions if s not in self.private]
                self._last_normal = normal[0]
            if self.active_session not in self.private:
                self._last_normal = self.active_session
            self._write_to_config()

            term.print(
                f"Closed workspace window: {name} "
                f"(kept; wake with /f workspace use {name})"
            )
            if was_active and target is not None:
                term.print(f"Switched to workspace: {self.active_session}")

    def close(self, name, term):
        if not name:
            return term.print("Missing argument: <name>")
        with self._transaction():
            self._sync_from_config()
            if name not in self.sessions:
                return term.print(f"Error: Workspace '{name}' not found.")

            was_active = name == self.active_session
            was_private = name in self.private

            # Активное пространство тоже можно закрыть: сначала уходим в другое
            target = None
            if was_active:
                target = self._pick_next(name)
                if target is not None:
                    res = send_ipc({
                        "action": "use_session",
                        "session": target,
                        "private": target in self.private,
                    })
                    if res.get("status") != "ok":
                        return term.print(f"IPC Error: {res.get('msg')}")

            res = send_ipc({"action": "close_session", "session": name})
            if res.get("status") != "ok":
                return term.print(f"IPC Error: {res.get('msg')}")

            self.sessions.remove(name)
            self.private.discard(name)

            # Обычное пространство должно оставаться всегда: если закрыли
            # последнее, main появляется заново (пустой, окно откроется при первом переходе).
            if not any(s not in self.private for s in self.sessions):
                self.sessions.insert(0, "main")
                if was_active and target is None:
                    target = "main"

            if was_active:
                self.active_session = target
            if self._last_normal not in self.sessions or self._last_normal in self.private:
                normal = [s for s in self.sessions if s not in self.private]
                self._last_normal = normal[0]
            if self.active_session not in self.private:
                self._last_normal = self.active_session
            self._write_to_config()

            if was_private:
                term.print(f"Closed private workspace: {name} (everything in it is wiped)")
            elif was_active and target == name:
                term.print(f"Reset workspace: {name} (the last workspace cannot disappear)")
            else:
                term.print(f"Closed workspace: {name}")
            if was_active and target != name:
                term.print(f"Switched to workspace: {self.active_session}")
