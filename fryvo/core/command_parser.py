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

import math
import os

from fryvo import __version__
from fryvo.core.ipc import send_ipc
from fryvo.core.search_engines import SearchEngineManager
from fryvo.core.history_manager import HistoryManager
from fryvo.core.bookmarks import BookmarkManager
from fryvo.core.downloads import DownloadManager
from fryvo.core.adblock import (
    DEFAULT_ENABLED,
    enabled_from_config,
    user_rules_path,
)
from fryvo.core.memory import MemoryMonitor, format_bytes
from fryvo.core.cmdparse import parse as parse_vim, ParseError
from fryvo.core.profile import ProfileStore
from fryvo.core.url_detect import looks_like_url, normalize_url
from fryvo.core import colors


class CommandParser:
    # Однобуквенные сокращения верхнеуровневых команд.
    # Полные имена команд по-прежнему работают как раньше.
    TOP_ALIASES = {
        "G": "GO",
        "O": "OPEN",
        "P": "PROFILE",
        "S": "SEARCH",
        "W": "WORKSPACE",
        "B": "BACK",
        "F": "FORWARD",
        "R": "RELOAD",
        "E": "ENGINE",
        "K": "BOOKMARK",
        "Y": "HISTORY",
        "I": "STATUS",  # I = info
        "H": "HELP",
        "M": "MUTE",
        "V": "VERSION",
        "X": "EXIT",
        "D": "DOWNLOAD",
        "A": "ADBLOCK",
    }

    SESSION_ALIASES = {
        "C": "CREATE",
        "L": "LIST",
        "U": "USE",
        "D": "CLOSE",  # D = delete/close
        "P": "PRIVATE",
    }

    ENGINE_ALIASES = {
        "L": "LIST",
        "S": "SET",
        "A": "ADD",
        "D": "DEL",
    }

    HISTORY_ALIASES = {
        "L": "LIST",
        "G": "GO",
        "C": "CLEAR",
        "D": "DEL",
    }

    BOOKMARK_ALIASES = {
        "A": "ADD",
        "L": "LIST",
        "G": "GO",
        "D": "DEL",
        "C": "CLEAR",
        "X": "EXPORT",
        "I": "IMPORT",
    }

    DOWNLOAD_ALIASES = {
        "L": "LIST",
    }

    def __init__(self, session_manager, terminal, config=None):
        self.sm = session_manager
        self.term = terminal
        self.config = config
        self.engines = SearchEngineManager(config)
        self.history = HistoryManager(config)
        self.bookmarks = BookmarkManager()
        self.downloads = DownloadManager()
        self.memory = MemoryMonitor()
        self.search_mode = False
        self.user = ProfileStore()

    def prompt_parts(self):
        """Приглашение как список (цвет, текст) - для любого способа ввода."""
        session = self.sm.active_session
        private = self.sm.is_private(session)
        name = f"private:{session}" if private else session
        name_style = "magenta" if private else "cyan"
        if self.search_mode:
            parts = [
                ("yellow", "search"), ("dim", "["), (name_style, name), ("dim", "|"),
                ("green", self.engines.current),
                ("dim", "]"),
            ]
            prompt_style = "yellow"
        else:
            parts = [
                ("green", "fryvo"), ("dim", "["), (name_style, name),
                ("dim", "]"),
            ]
            prompt_style = "green"
        parts += self._ram_prompt_parts()
        parts.append((prompt_style, "> "))
        return parts

    def _ram_indicator_enabled(self):
        if self.config is None:
            return True
        value = self.config.data.get("ram_indicator")
        return value is not False

    def _ram_prompt_parts(self):
        if not self._ram_indicator_enabled():
            return []
        indicator = self.memory.indicator()
        if indicator is None:
            return []
        text, style = indicator
        return [("dim", " "), (style, f"RAM {text}")]

    def prompt(self):
        """Строка для обычного input() (с readline)."""
        return "".join(colors.rl(text, style) for style, text in self.prompt_parts())

    def completion_context(self):
        """Данные для Tab-автодополнения (см. fryvo.core.completion)."""
        session = self.sm.active_session
        workspaces = list(getattr(self.sm, "sessions", None) or [session])
        private = set(getattr(self.sm, "private", None) or ())
        history = []
        if not self.sm.is_private(session):
            try:
                history = self.history.recent_urls(session)
            except Exception:
                history = []
        try:
            bookmarks = self.bookmarks.entries()
        except Exception:
            bookmarks = []
        return {
            "workspaces": workspaces,
            "private": private,
            "engines": list(self.engines.engines),
            "aliases": dict(self.engines.aliases),
            "history": history,
            "bookmarks": bookmarks,
        }

    def parse(self, raw_input):
        raw_input = raw_input.strip()
        if not raw_input:
            return

        # Режим поиска: всё, что не команда, считается поисковым запросом
        if self.search_mode and not raw_input.startswith("/"):
            return self.cmd_search(raw_input)

        # Авто-детект обычных URL (обычный текст не ищем автоматически)
        if looks_like_url(raw_input):
            return self.cmd_go(normalize_url(raw_input))

        # Команды в стиле vim (/fx, /fbb, /f3b, /fes ddg) и старый синтаксис (/F ...)
        try:
            commands = parse_vim(raw_input)
        except ParseError as e:
            self.term.print(f"Error: {e}")
            return

        if commands is None:
            if raw_input.startswith("/"):
                self.term.print(
                    "Invalid command prefix.\n\nAll FRYVO commands must begin with:\n\n"
                    "/F  (or /FRYVO)\n\nExample:\n\n/F S minecraft"
                )
            else:
                self.term.print(
                    f"Not a URL or command: {raw_input}\n"
                    f"Search it:  /F SEARCH {raw_input}   or   /FS {raw_input}\n"
                    "Commands:   /F HELP"
                )
            return

        if not commands:
            if self.search_mode:
                self.search_mode = False
                self.term.print("Search mode off.")
            else:
                self.term.print("Type /F HELP to see the commands.")
            return

        for tokens in commands:
            self._execute(" ".join(tokens))

    def _execute(self, line):
        parts = line.split(" ", 1)
        cmd_base = parts[0].upper()
        args = parts[1] if len(parts) > 1 else ""

        # Разворачиваем однобуквенное сокращение в полное имя
        cmd_base = self.TOP_ALIASES.get(cmd_base, cmd_base)
        # WORKSPACE - новое имя для SESSION; старое SESSION продолжает работать
        if cmd_base == "WORKSPACE":
            cmd_base = "SESSION"

        cmd_full = cmd_base
        sub_args = args

        if cmd_base in ["SESSION", "ENGINE", "HISTORY", "BOOKMARK", "DOWNLOAD"]:
            sub_parts = args.split(" ", 1)
            if sub_parts and sub_parts[0]:
                sub_cmd = sub_parts[0].upper()
                alias_table = {
                    "SESSION": self.SESSION_ALIASES,
                    "ENGINE": self.ENGINE_ALIASES,
                    "HISTORY": self.HISTORY_ALIASES,
                    "BOOKMARK": self.BOOKMARK_ALIASES,
                    "DOWNLOAD": self.DOWNLOAD_ALIASES,
                }[cmd_base]
                sub_cmd = alias_table.get(sub_cmd, sub_cmd)
                sub_args = sub_parts[1] if len(sub_parts) > 1 else ""
                cmd_full = f"{cmd_base}_{sub_cmd}"

        # Роутинг команд
        if cmd_full == "GO" or cmd_full == "OPEN":
            self.cmd_go(sub_args)
        elif cmd_full == "SEARCH":
            self.cmd_search(sub_args)
        elif cmd_full in ["BACK", "FORWARD"]:
            self.send_nav(cmd_full.lower())
        elif cmd_full == "RELOAD":
            self.cmd_reload(sub_args)
        elif cmd_full == "STOP":
            self.send_nav("stop")
        elif cmd_full == "HARDRELOAD":
            self.send_nav("hard_reload")
        elif cmd_full == "FIND":
            self.cmd_find(sub_args)
        elif cmd_full == "MUTE":
            self.cmd_mute(sub_args)
        elif cmd_full == "ZOOM":
            self.cmd_zoom(sub_args)
        elif cmd_full == "SESSION_CREATE":
            self.sm.create(sub_args, self.term)
        elif cmd_full == "SESSION_PRIVATE":
            self.sm.create_private(sub_args, self.term)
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
        elif cmd_full == "HISTORY_LIST":
            self.cmd_history_list(sub_args)
        elif cmd_full == "HISTORY_GO":
            self.cmd_history_go(sub_args)
        elif cmd_full == "HISTORY_CLEAR":
            self.cmd_history_clear(sub_args)
        elif cmd_full == "HISTORY_DEL":
            self.cmd_history_del(sub_args)
        elif cmd_full == "BOOKMARK_ADD":
            self.cmd_bookmark_add(sub_args)
        elif cmd_full == "BOOKMARK_LIST":
            self.bookmarks.list(self.term)
        elif cmd_full == "BOOKMARK_GO":
            self.cmd_bookmark_go(sub_args)
        elif cmd_full == "BOOKMARK_DEL":
            self.cmd_bookmark_del(sub_args)
        elif cmd_full == "BOOKMARK_CLEAR":
            self.bookmarks.clear(self.term)
        elif cmd_full == "BOOKMARK_EXPORT":
            self.cmd_bookmark_export(sub_args)
        elif cmd_full == "BOOKMARK_IMPORT":
            self.cmd_bookmark_import(sub_args)
        elif cmd_full == "DOWNLOAD":
            self.term.print("Usage: /F DOWNLOAD [LIST] [all]  (short: /fdl)")
        elif cmd_full == "DOWNLOAD_LIST":
            self.downloads.list(self.term, sub_args)
        elif cmd_full == "PROFILE":
            self.cmd_profile(sub_args)
        elif cmd_full == "ADBLOCK":
            self.cmd_adblock(sub_args)
        elif cmd_full in ("RAM", "MEMORY"):
            self.cmd_ram(sub_args)
        elif cmd_full == "STATUS":
            self.cmd_status()
        elif cmd_full == "HELP":
            self.cmd_help()
        elif cmd_full == "VERSION":
            self.term.print(f"FRYVO Browser v{__version__}")
        elif cmd_full == "EXIT":
            self.term.print("Exiting FRYVO...")
            send_ipc({"action": "exit"})
            import sys
            sys.exit(0)
        else:
            self.term.print(f"Unknown FRYVO command: {cmd_base}")

    def cmd_go(self, args, record=True):
        if not args:
            return self.term.print("Missing argument: <url>")
        args = normalize_url(args)
        # Историю пишет демон по факту успешной загрузки страницы
        # (loadFinished), а не CLI сразу после отправки команды:
        # так туда попадают и клики по ссылкам внутри страницы, и не
        # попадают неудачные переходы.
        res = send_ipc({
            "action": "go",
            "session": self.sm.active_session,
            "url": args,
            "record": record,
            "private": self.sm.is_private(self.sm.active_session),
        })
        if res.get("status") == "ok":
            self.term.print("Opening browser window...")
        else:
            self.term.print(f"Browser Error: {res.get('msg')}")

    def cmd_search(self, args):
        if not args:
            self.search_mode = True
            return self.term.print("Search mode on. Type a query, /F leaves the mode.")
        self.cmd_go(self.engines.build_url(args))

    def _private_no_history(self):
        if self.sm.is_private(self.sm.active_session):
            self.term.print("Private workspaces keep no history.")
            return True
        return False

    def cmd_history_list(self, args):
        if self._private_no_history():
            return
        self.history.list_history(self.sm.active_session, self.term, args)

    def cmd_history_go(self, args):
        if self._private_no_history():
            return
        raw = (args or "").strip()
        if not raw.isdigit():
            return self.term.print("Usage: /F HISTORY GO <number>  (see /F HISTORY LIST for numbers)")
        try:
            idx = int(raw)
        except ValueError:
            return self.term.print("Usage: /F HISTORY GO <number>  (see /F HISTORY LIST for numbers)")
        url = self.history.get_url(self.sm.active_session, idx)
        if url is None:
            return self.term.print(f"No history entry #{idx} for workspace '{self.sm.active_session}'.")
        # record=False - не плодим дубликаты при повторном переходе из истории
        self.cmd_go(url, record=False)

    def cmd_history_clear(self, args):
        arg = args.strip()
        if arg.upper() == "ALL":
            self.history.clear_all(self.term)
        elif arg:
            # История любого пространства по имени, в том числе уже закрытого
            if arg in self.sm.private:
                self.term.print("Private workspaces keep no history.")
            elif arg not in self.sm.sessions and arg not in self.history.load_data():
                self.term.print(f"No workspace or history named '{arg}'.")
            else:
                self.history.clear(arg, self.term)
        elif not self._private_no_history():
            self.history.clear(self.sm.active_session, self.term)

    def cmd_history_del(self, args):
        parts = args.split()
        if not parts or not parts[0].isdigit():
            return self.term.print("Usage: /F HISTORY DEL <number> [workspace]  (numbers: /F HISTORY LIST)")
        try:
            index = int(parts[0])
        except ValueError:
            return self.term.print("Usage: /F HISTORY DEL <number> [workspace]  (numbers: /F HISTORY LIST)")
        ws = parts[1] if len(parts) > 1 else self.sm.active_session
        if ws in self.sm.private:
            return self.term.print("Private workspaces keep no history.")
        self.history.delete_entry(ws, index, self.term)

    def cmd_bookmark_add(self, args):
        args = (args or "").strip()
        if not args:
            return self.term.print(
                "Usage: /F BOOKMARK ADD <url> [title]"
            )
        parts = args.split(None, 1)
        url = parts[0]
        title = parts[1] if len(parts) > 1 else ""
        self.bookmarks.add(url, title, self.term)

    def cmd_bookmark_go(self, args):
        arg = (args or "").strip()
        if not arg.isdigit():
            return self.term.print(
                "Usage: /F BOOKMARK GO <number>  (numbers: /F BOOKMARK LIST)"
            )
        try:
            index = int(arg)
        except ValueError:
            return self.term.print(
                "Usage: /F BOOKMARK GO <number>  (numbers: /F BOOKMARK LIST)"
            )
        url = self.bookmarks.get_url(index)
        if url is None:
            return self.term.print(f"No bookmark #{index}.")
        self.cmd_go(url)

    def cmd_bookmark_del(self, args):
        arg = (args or "").strip()
        if not arg.isdigit():
            return self.term.print(
                "Usage: /F BOOKMARK DEL <number>  (numbers: /F BOOKMARK LIST)"
            )
        try:
            index = int(arg)
        except ValueError:
            return self.term.print(
                "Usage: /F BOOKMARK DEL <number>  (numbers: /F BOOKMARK LIST)"
            )
        self.bookmarks.delete(index, self.term)

    def cmd_bookmark_export(self, args):
        path = (args or "").strip() or os.path.expanduser(
            "~/fryvo-bookmarks.json"
        )
        self.bookmarks.export(path, self.term)

    def cmd_bookmark_import(self, args):
        path = (args or "").strip()
        if not path:
            return self.term.print("Usage: /F BOOKMARK IMPORT <file>")
        self.bookmarks.import_file(path, self.term)

    def cmd_logout(self):
        res = send_ipc({"action": "clear_logins"})
        if res.get("status") == "ok":
            self.term.print(
                "Signed out of all sites: cookies and cache of the profile are cleared.\n"
                "Reload open pages. Some sites also keep data in local storage and may remember you."
            )
        else:
            self.term.print(f"Browser Error: {res.get('msg')}")

    def cmd_find(self, args):
        arg = (args or "").strip()
        if not arg:
            return self.term.print(
                "Usage: /F FIND <text> | /F FIND NEXT | /F FIND PREV | /F FIND CLEAR"
            )
        request = {"action": "find", "session": self.sm.active_session}
        upper = arg.upper()
        if upper == "NEXT":
            request["next"] = True
        elif upper == "PREV":
            request["prev"] = True
        elif upper == "CLEAR":
            request["clear"] = True
        else:
            request["text"] = arg
        res = send_ipc(request)
        if res.get("status") != "ok":
            return self.term.print(f"Browser Error: {res.get('msg')}")
        if request.get("clear"):
            return self.term.print("Find cleared.")
        matches = res.get("matches", 0)
        if matches:
            self.term.print(f"Match {res.get('active', 0)} of {matches}")
        else:
            self.term.print("Not found")

    def cmd_mute(self, args):
        arg = (args or "").strip().lower()
        if arg in ("", "toggle"):
            mode = "toggle"
        elif arg in ("on", "true", "mute", "1"):
            mode = "on"
        elif arg in ("off", "false", "unmute", "0"):
            mode = "off"
        else:
            return self.term.print("Usage: /F MUTE [ON|OFF|TOGGLE]")
        res = send_ipc(
            {"action": "mute", "session": self.sm.active_session, "mode": mode}
        )
        if res.get("status") != "ok":
            return self.term.print(f"Browser Error: {res.get('msg')}")
        if res.get("muted"):
            self.term.print("Audio muted.")
        else:
            self.term.print("Audio unmuted.")

    def cmd_zoom(self, args):
        arg = (args or "").strip()
        upper = arg.upper()
        request = {"action": "zoom", "session": self.sm.active_session}
        if upper == "IN":
            request["mode"] = "in"
        elif upper == "OUT":
            request["mode"] = "out"
        elif upper == "RESET":
            request["mode"] = "reset"
        elif arg:
            value = arg[:-1] if arg.endswith("%") else arg
            try:
                percent = float(value)
            except ValueError:
                percent = None
            if percent is None or not math.isfinite(percent) or percent <= 0:
                return self.term.print(
                    "Usage: /F ZOOM IN|OUT|RESET|<percent>  (e.g. /F ZOOM 150)"
                )
            request["mode"] = "percent"
            request["percent"] = percent
        else:
            return self.term.print(
                "Usage: /F ZOOM IN|OUT|RESET|<percent>  (e.g. /F ZOOM 150)"
            )
        res = send_ipc(request)
        if res.get("status") != "ok":
            return self.term.print(f"Browser Error: {res.get('msg')}")
        percent = res.get("percent")
        if percent is None:
            percent = round(float(res.get("factor", 1.0)) * 100)
        self.term.print(f"Zoom: {percent}%")

    def cmd_reload(self, args=""):
        arg = (args or "").strip().lower()
        if not arg:
            self.send_nav("reload")
        elif arg in ("hard", "bypass", "nocache", "no-cache"):
            self.send_nav("hard_reload")
        else:
            self.term.print("Usage: /F RELOAD [HARD]")

    def send_nav(self, action):
        res = send_ipc({"action": action, "session": self.sm.active_session})
        if res.get("status") == "ok":
            if action == "back":
                self.term.print("Navigated back.")
            elif action == "forward":
                self.term.print("Navigated forward.")
            elif action == "reload":
                self.term.print("Reloaded page.")
            elif action == "hard_reload":
                self.term.print("Reloaded page (cache bypassed).")
            elif action == "stop":
                self.term.print("Stopped loading.")
        else:
            self.term.print(f"Browser Error: {res.get('msg')}")

    def cmd_profile(self, args):
        parts = args.split(None, 2)
        if parts and parts[0].upper() == "LOGOUT":
            return self.cmd_logout()
        if not parts:
            self.user.load()
            self.term.print(self.user.card(self.engines.current))
            return self.term.print(
                "Change:  /F PROFILE SET NAME <name>\n"
                "         /F PROFILE SET LANG <code>   (ru, en, ky, ru-RU; AUTO = system default)\n"
                "         /F PROFILE LOGOUT            (sign out of all sites)"
            )
        if parts[0].upper() != "SET" or len(parts) < 3:
            return self.term.print(
                "Usage: /F PROFILE | /F PROFILE SET NAME <name> | /F PROFILE SET LANG <code>"
            )
        key, value = parts[1].upper(), parts[2]
        try:
            if key == "NAME":
                self.user.set_name(value)
                self.term.print(f"Name set to: {self.user.name}")
            elif key in ("LANG", "LANGUAGE"):
                self.user.set_lang(value)
                res = send_ipc({
                    "action": "set_language",
                    "lang": self.user.lang,
                    "accept_language": self.user.accept_language(),
                })
                if res.get("status") == "ok":
                    self.term.print(
                        f"Language set to: {self.user.lang_label()}\n"
                        "Applied to the browser immediately; open pages were reloaded."
                    )
                else:
                    self.term.print(
                        f"Language set to: {self.user.lang_label()}\n"
                        f"Browser Error: {res.get('msg')}\n"
                        "Restart FRYVO (/FX, then run it again) to apply it to the browser."
                    )
            else:
                self.term.print(f"Unknown profile setting: {parts[1]} (use NAME or LANG)")
        except ValueError as e:
            self.term.print(f"Error: {e}")

    def cmd_adblock(self, args):
        arg = (args or "").strip().upper()
        if arg in ("ON", "OFF"):
            enabled = arg == "ON"
            if self.config is not None:
                with self.config.transaction():
                    self.config.data["adblock"] = enabled
            res = send_ipc({"action": "adblock", "enabled": enabled})
            if res.get("status") == "ok":
                state = "enabled" if res.get("enabled", enabled) else "disabled"
                self.term.print(
                    f"Ad blocking {state}. "
                    f"Blocked this session: {res.get('blocked', 0)}."
                )
            else:
                self.term.print(
                    f"Ad blocking {'enabled' if enabled else 'disabled'} in config; "
                    f"daemon is not running ({res.get('msg')}). "
                    "It will apply on the next start."
                )
            return

        if arg == "RELOAD":
            res = send_ipc({"action": "adblock_reload"})
            if res.get("status") == "ok":
                self.term.print(
                    f"Ad block rules reloaded: {res.get('rules', 0)} rule(s)."
                )
            else:
                self.term.print(
                    f"Ad block rules could not be reloaded: {res.get('msg')}"
                )
            return

        if arg not in ("", "STATUS"):
            return self.term.print(
                "Usage: /F ADBLOCK [ON|OFF|STATUS|RELOAD]"
            )

        res = send_ipc({"action": "adblock_status"})
        if res.get("status") == "ok":
            enabled = bool(res.get("enabled"))
            blocked = res.get("blocked", 0)
            rules = res.get("rules", 0)
            self.term.print(
                f"Ad blocking: {'on' if enabled else 'off'}\n"
                f"Blocked this session: {blocked}\n"
                f"Rules: {rules}\n"
                f"User list: {user_rules_path()} (optional; one domain or /path/ per line)"
            )
        else:
            enabled = (
                enabled_from_config(self.config)
                if self.config is not None
                else DEFAULT_ENABLED
            )
            self.term.print(
                f"Ad blocking: {'on' if enabled else 'off'} (configured)\n"
                f"Daemon is not running: {res.get('msg')}"
            )

    def cmd_ram(self, args):
        arg = (args or "").strip().upper()
        if arg in ("ON", "OFF"):
            enabled = arg == "ON"
            if self.config is not None:
                with self.config.transaction():
                    self.config.data["ram_indicator"] = enabled
            self.term.print(
                f"RAM indicator {'on' if enabled else 'off'}."
            )
            return
        if arg not in ("", "STATUS"):
            return self.term.print("Usage: /F RAM [ON|OFF|STATUS]")

        data = self.memory.snapshot(force=True)
        if not data.get("running"):
            return self.term.print("FRYVO RAM: daemon is not running.")
        lines = [
            f"FRYVO RAM: {format_bytes(data.get('used'))} "
            f"in {data.get('process_count', 0)} process(es)"
        ]
        if data.get("system_total") and data.get("system_available") is not None:
            lines.append(
                f"System: {format_bytes(data.get('system_available'))} "
                f"available of {format_bytes(data.get('system_total'))}"
            )
        lines.append(
            f"Prompt indicator: {'on' if self._ram_indicator_enabled() else 'off'}"
        )
        self.term.print("\n".join(lines))

    def cmd_status(self):
        active = self.sm.active_session
        url = "(unknown)"
        title = ""
        zoom = 100
        error = ""
        muted = False
        found = False
        has_window = None
        sleeping = False

        res = send_ipc({"action": "get_sessions_info"})
        if res.get("status") == "ok":
            for s in res.get("sessions", []):
                if s["name"] == active:
                    url = s.get("url", "(unknown)")
                    title = s.get("title", "")
                    zoom = s.get("zoom", 100)
                    error = s.get("error", "")
                    muted = bool(s.get("muted", False))
                    found = True
                    has_window = s.get("has_window")
                    sleeping = bool(s.get("sleeping"))
                    break
        else:
            url = f"(error: {res.get('msg')})"

        label = f"{active} (private)" if self.sm.is_private(active) else active
        text = (
            "FRYVO STATUS\n\n"
            f"  Workspace: {label}\n"
            f"  Title:     {title or '(no title)'}\n"
            f"  URL:       {url}\n"
            f"  Engine:    {self.engines.current}\n"
            f"  Zoom:      {zoom}%"
        )
        if muted:
            text += "\n  Audio:     muted"
        if not found or has_window is False:
            text += "\n  Window:    not open"
        elif sleeping:
            text += "\n  Window:    sleeping (page discarded)"
        mem = self.memory.snapshot()
        if mem.get("running"):
            text += (
                f"\n  RAM:       {format_bytes(mem.get('used'))} "
                f"({mem.get('process_count', 0)} proc)"
            )
        if mem.get("system_total") and mem.get("system_available") is not None:
            text += (
                f"\n  System:    {format_bytes(mem.get('system_available'))} free "
                f"of {format_bytes(mem.get('system_total'))}"
            )
        adblock_info = res.get("adblock") if res.get("status") == "ok" else None
        if isinstance(adblock_info, dict):
            text += (
                f"\n  Ad block:  {'on' if adblock_info.get('enabled') else 'off'} "
                f"({adblock_info.get('blocked', 0)} blocked)"
            )
        if error:
            text += f"\n  Error:     failed to load {error}"
        self.term.print(text)

    def cmd_help(self):
        # Справка печатается уже раскрашенной, без автоподсветки
        out = getattr(self.term, "print_raw", self.term.print)
        out(colors.highlight_help("""FRYVO COMMANDS

COMMAND SYNTAX
  Every command starts with /f (or /fryvo); the space after /f is optional.
  Short forms are the lowercase letters in [brackets], e.g. go[g] -> /fg.
  Commands are case-insensitive; short letters can be chained and a number
  repeats a no-argument command (vim style):
    /fb             go back
    /fbb            go back twice
    /f3b            go back 3 times
    /fbr            go back, then reload
    /fg site.com    open site.com
    /fes ddg        switch the search engine to duckduckgo
    /fz in          zoom the page in
    /fu             reload bypassing the cache
    /fx             close FRYVO
  A command with an argument (<...>) must be the last one in a chain.
  A bare address like example.com opens directly (http:// is added).
  Plain text is not searched automatically: use /fs <query>.
  Press Tab to complete commands, chains, full words, workspace names,
  engines/aliases, history URLs and bookmark numbers.

NAVIGATION
  /f go[g] <url>             open a URL in the active workspace
  /f open[o] <url>           same as go
  /f search[s] <query>       search the query with the current engine
  /f search[s]               turn search mode on (see SEARCH MODE)
  /f back[b]                 go back in the page history
  /f forward[f]              go forward in the page history
  /f reload[r]               reload the current page
  /f reload hard             reload the page bypassing the http cache
  /f hardreload[u]           short form of /f reload hard; also Ctrl+Shift+R
  /f stop[t]                 stop loading the current page
  How it works: the QtWebEngine daemon opens pages in the active workspace.
  Only successful loads are written to history; Back/Forward do not create
  duplicates. A hidden workspace page is discarded from RAM and restored
  when shown again.

SEARCH MODE
  /f search[s] without a query switches the prompt to
  search[workspace|engine]>. Anything typed without /f becomes a search
  query for the active engine. Normal commands still work inside it
  (/fb, /fes ddg, ...); /fg opens a URL. A bare /f turns search mode off.

FIND ON PAGE
  /f find[n] <text>          highlight and jump to the first match; prints
                             "Match N of M" or "Not found"
  /f find[n] next            jump to the next match
  /f find[n] prev            jump to the previous match
  /f find[n] clear           remove highlighting and forget the query
  How it works: the query is sent to the current page via QtWebEngine's
  findText; next/prev repeat the last query, clear resets it.

ZOOM
  /f zoom[z] in              zoom in one step (x1.1)
  /f zoom[z] out             zoom out one step (/1.1)
  /f zoom[z] reset           reset zoom to 100%
  /f zoom[z] <percent>       set zoom, e.g. /fz 150 (limits 25-500%)
  How it works: changes the view zoom factor of the active page only;
  hotkeys Ctrl++, Ctrl+-, Ctrl+0 do the same. /fi shows current zoom.
  The zoom of each workspace is saved to disk and restored on the next
  launch.

AUDIO
  /f mute[m] [on|off|toggle]  mute, unmute or toggle page audio (default:
                              toggle; Ctrl+M does toggle)
  How it works: sets QtWebEngine's audioMuted flag on the existing page;
  no extra windows or processes are created. /fi shows "Audio: muted".
  The mute state of each workspace is saved and restored on the next
  launch.

SEARCH ENGINES
  /f engine[e] list[l]               show engines and the active one
  /f engine[e] set[s] <name>         choose default engine, e.g. /fes ddg
  /f engine[e] add[a] <name> <url>   add/override engine; url needs {q}
  /f engine[e] del[d] <name>         remove an engine (presets too)
  How it works: short aliases ddg, g, b, y resolve to engine names; /f
  search builds the search URL from the active template. Custom engines
  and the active choice are saved in config.json.

HISTORY
  One list per workspace, saved to disk (private workspaces keep none).
  /f history[y] list[l] [all]        show recent entries; all = every
                                     workspace without a limit
  /f history[y] go[g] <number>       open an entry by number (no duplicate)
  /f history[y] del[d] <n> [name]    delete one entry
  /f history[y] clear[c] [name|all]  clear one workspace or all history
  How it works: the daemon records every successful load, including clicks
  on links inside the page; failed loads and Back/Forward are not recorded.

BOOKMARKS
  Shared numbered list in bookmarks.json, independent of workspaces.
  /f bookmark[k] add[a] <url> [title]  save a URL; duplicate updates title
  /f bookmark[k] list[l]               show the numbered list
  /f bookmark[k] go[g] <number>        open a bookmark by number
  /f bookmark[k] del[d] <number>       delete one bookmark
  /f bookmark[k] clear[c]              delete all bookmarks
  /f bookmark[k] export[x] [file]      write all bookmarks to a JSON file
                                       (default: ~/fryvo-bookmarks.json)
  /f bookmark[k] import[i] <file>      read a JSON file and merge it into
                                       the list (titles of existing
                                       bookmarks are updated)
  How it works: bookmarks are stored and read only by the CLI (JSON on
  disk), so the browser daemon spends no RAM on them; go uses normal
  navigation and records the visit in the workspace history. export and
  import round-trip the same JSON format, so a file can be moved to
  another machine.

DOWNLOADS
  Files saved by the browser, newest first, one list for all workspaces.
  /f download[d] list[l] [all]  show recent downloads with their state,
                                size on disk and source URL (short: /fdl,
                                /fdl all shows everything)
  How it works: the daemon records every download into downloads.json
  with its URL and final state (done, cancelled, interrupted); the list
  shows the file size while the file is on disk and marks missing files.
  The last 500 entries are kept. Downloads made in private workspaces are
  saved to disk but not added to this list.

WORKSPACES
  A named browser window with its own page and history.
  /f workspace[w] create[c] <name> [private]  create, e.g. /fwc study
  /f workspace[w] private[p] [name]           create private, e.g. /fwp
  /f workspace[w] list[l]                     list workspaces
  /f workspace[w] use[u] <name>               switch/focus workspace
  /f workspace[w] close[d] <name>             close (the current one too)
  Names: Latin letters, digits, - and _ (study, work-2).
  How it works: all normal workspaces share cookies and logins (one
  profile); private workspaces have their own in-memory cookies, keep no
  history and are wiped when FRYVO exits. The active workspace is shown in
  the prompt: fryvo[main]> or fryvo[private:name]>.
  Closing a normal workspace window puts it to sleep: the workspace stays in
  /f workspace list, but its page is discarded (not rendered, no renderer
  memory); /f workspace use wakes it. Closing a private window wipes its
  cookies/cache immediately; the name stays and reopening starts clean.
  Created but never-opened workspaces get a window only on first use/go.
  The last page, zoom and mute of a workspace are restored on the next
  launch (private workspaces restore nothing).
  /f session ... still works as the old name for /f workspace.

PROFILE
  /f profile[p]                      show name, language and engine
  /f profile[p] set name <name>      change the profile name
  /f profile[p] set lang <code>      page language: ru, en, ky, ru-RU;
                                     auto = system default
  /f profile[p] logout               sign out of all sites
  How it works: setting lang updates Accept-Language on every profile and
  reloads open http/https pages immediately, without restarting. logout
  clears cookies, http cache and visited links of the shared profile.

AD BLOCKING
  /f adblock[a] [on|off|status|reload]
                    enable/disable the blocker, show session statistics
                    or reload the optional user list
  How it works: the daemon intercepts network requests in QtWebEngine and
  blocks known ad/tracker domains and ad paths before they are downloaded,
  so blocked banners cost no RAM. The built-in list covers major ad
  networks; an optional ~/.config/fryvo/adblock.txt adds one domain or
  /path/ per line (# starts a comment). The setting is saved in config.json
  and works in private workspaces too. Top-level page navigation is never
  blocked.

MEMORY
  /f ram [on|off|status]   show FRYVO/system RAM or toggle the prompt
                           indicator (also /f memory)
  How it works: the indicator after the workspace name, e.g.
  fryvo[main] RAM 312M>, sums PSS of the daemon and its QtWebEngineProcess
  children from /proc (shared pages are counted once; RSS is the fallback
  if smaps_rollup is unavailable); the color reflects free system memory
  (green, yellow below 20%, red below 10%). /f status shows the same
  details. Values are cached for one second.

SYSTEM
  /f status[i]     workspace, title, URL, engine, zoom, audio, window state,
                   RAM, ad block and load error
  /f help[h]       this help
  /f version[v]    show FRYVO version
  /f exit[x]       close all windows and stop the daemon
  How it works: Ctrl+C in the terminal closes only the CLI; the daemon and
  open pages keep running. /f exit stops the daemon and closes everything.
  Environment: FRYVO_GPU=1 enables hardware rendering instead of the default
  software renderer (restart the daemon to apply; unset if unstable)."""))
