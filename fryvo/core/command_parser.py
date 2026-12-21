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

from fryvo import __version__
from fryvo.core.ipc import send_ipc
from fryvo.core.search_engines import SearchEngineManager
from fryvo.core.history_manager import HistoryManager
from fryvo.core.bookmarks import BookmarkManager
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
    }

    def __init__(self, session_manager, terminal, config=None):
        self.sm = session_manager
        self.term = terminal
        self.config = config
        self.engines = SearchEngineManager(config)
        self.history = HistoryManager(config)
        self.bookmarks = BookmarkManager()
        self.search_mode = False
        self.user = ProfileStore()

    def prompt_parts(self):
        """Приглашение как список (цвет, текст) - для любого способа ввода."""
        session = self.sm.active_session
        private = self.sm.is_private(session)
        name = f"private:{session}" if private else session
        name_style = "magenta" if private else "cyan"
        if self.search_mode:
            return [
                ("yellow", "search"), ("dim", "["), (name_style, name), ("dim", "|"),
                ("green", self.engines.current),
                ("dim", "]"), ("yellow", "> "),
            ]
        return [
            ("green", "fryvo"), ("dim", "["), (name_style, name),
            ("dim", "]"), ("green", "> "),
        ]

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

        if cmd_base in ["SESSION", "ENGINE", "HISTORY", "BOOKMARK"]:
            sub_parts = args.split(" ", 1)
            if sub_parts and sub_parts[0]:
                sub_cmd = sub_parts[0].upper()
                alias_table = {
                    "SESSION": self.SESSION_ALIASES,
                    "ENGINE": self.ENGINE_ALIASES,
                    "HISTORY": self.HISTORY_ALIASES,
                    "BOOKMARK": self.BOOKMARK_ALIASES,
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
        elif cmd_full == "PROFILE":
            self.cmd_profile(sub_args)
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
        if not args or not args.strip().lstrip("-").isdigit():
            return self.term.print("Usage: /F HISTORY GO <number>  (see /F HISTORY LIST for numbers)")
        idx = int(args.strip())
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
            elif arg not in self.sm.sessions and arg not in self.history.data:
                self.term.print(f"No workspace or history named '{arg}'.")
            else:
                self.history.clear(arg, self.term)
        elif not self._private_no_history():
            self.history.clear(self.sm.active_session, self.term)

    def cmd_history_del(self, args):
        parts = args.split()
        if not parts or not parts[0].isdigit():
            return self.term.print("Usage: /F HISTORY DEL <number> [workspace]  (numbers: /F HISTORY LIST)")
        ws = parts[1] if len(parts) > 1 else self.sm.active_session
        if ws in self.sm.private:
            return self.term.print("Private workspaces keep no history.")
        self.history.delete_entry(ws, int(parts[0]), self.term)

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
        index = int(arg)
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
        self.bookmarks.delete(int(arg), self.term)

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
            if percent is None or not (percent > 0):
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

    def cmd_status(self):
        active = self.sm.active_session
        url = "(unknown)"
        title = ""
        zoom = 100
        error = ""
        muted = False

        res = send_ipc({"action": "get_sessions_info"})
        if res.get("status") == "ok":
            for s in res.get("sessions", []):
                if s["name"] == active:
                    url = s.get("url", "(unknown)")
                    title = s.get("title", "")
                    zoom = s.get("zoom", 100)
                    error = s.get("error", "")
                    muted = bool(s.get("muted", False))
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
        if error:
            text += f"\n  Error:     failed to load {error}"
        self.term.print(text)

    def cmd_help(self):
        # Справка печатается уже раскрашенной, без автоподсветки
        out = getattr(self.term, "print_raw", self.term.print)
        out(colors.highlight_help("""FRYVO COMMANDS

How to type a command
  Start with /F (or /FRYVO). The space after it is optional.
  Every word has a one-letter short form shown in [brackets].
  Short letters can be chained, and a number repeats a command (vim style):

    /FB            back                  /FBB        back twice
    /F3B           back 3 times          /FBR        back, then reload
    /FG site.com   open site.com         /FES ddg    use the ddg engine
    /FX            exit

  A command that takes an argument (<...>) must be the last one in a chain.
  Typing a bare address like example.com (no spaces) opens it directly.
  Plain text is not searched automatically: use /FS <query> or /F SEARCH <query>.
  Press Tab to complete commands (/fg, /fes, ...), full words, workspace
  names, engines/aliases and URLs from the current workspace history.

Navigation
  /F GO[G] <url>            open a page (OPEN[O] works too)
  /F SEARCH[S] <query>      search with the current engine
  /F SEARCH[S]              turn search mode on (see below)
  /F BACK[B]                go back
  /F FORWARD[F]             go forward
  /F RELOAD[R]              reload the page
  /F RELOAD HARD            reload bypassing the cache (also Ctrl+Shift+R)
  /F STOP[T]                stop loading the current page

Search mode
  /FS without a query turns search mode on. The prompt changes to
  search[workspace|engine]> and anything you type without /F is searched.
  Commands still work inside it (/FB, /FES ddg, ...); use /FG to open a URL.
  A bare /F leaves search mode.

Find on page
  /F FIND <text>            find text on the page (shows "Match N of M")
  /F FIND NEXT              next match
  /F FIND PREV              previous match
  /F FIND CLEAR             clear search highlighting

Zoom
  /F ZOOM IN|OUT|RESET|<N>  zoom page: step x1.1, reset, or set percent
                            (limits 25-500%); also Ctrl++, Ctrl+-, Ctrl+0

Audio
  /F MUTE[M] [ON|OFF|TOGGLE]  mute/unmute page audio (default: toggle; Ctrl+M)

Search engines
  /F ENGINE[E] LIST[L]              show engines
  /F ENGINE[E] SET[S] <name>        choose the default engine, e.g. /FES ddg
  /F ENGINE[E] ADD[A] <name> <url>  add or override an engine; url must contain {q}
  /F ENGINE[E] DEL[D] <name>        remove an engine (including a preset)

History (kept per workspace, saved to disk)
  /F HISTORY[Y] LIST[L] [ALL]       current workspace history (ALL: every workspace, no limit)
  /F HISTORY[Y] GO[G] <number>      open an entry from the list
  /F HISTORY[Y] DEL[D] <n> [name]   delete one entry (number from the list)\n  /F HISTORY[Y] CLEAR[C] [name|ALL] clear history of a workspace (default: current) or ALL

Bookmarks (numbered list saved on disk, shared by all workspaces)
  /F BOOKMARK[K] ADD[A] <url> [title]  save a page, e.g. /FKA example.com Example
  /F BOOKMARK[K] LIST[L]               show bookmarks
  /F BOOKMARK[K] GO[G] <number>        open a bookmark by number
  /F BOOKMARK[K] DEL[D] <number>       delete one bookmark
  /F BOOKMARK[K] CLEAR[C]              delete all bookmarks
  Bookmarks live only in the CLI (JSON on disk), so they use no browser RAM.

Workspaces (a named browser window with its own page and history)
  /F WORKSPACE[W] CREATE[C] <name>  create a workspace, e.g. /FWC study
  /F WORKSPACE[W] PRIVATE[P] [name] create a private workspace, e.g. /FWP
  /F WORKSPACE[W] LIST[L]           list workspaces
  /F WORKSPACE[W] USE[U] <name>     switch to a workspace
  /F WORKSPACE[W] CLOSE[D] <name>   close a workspace (the current one too)
  Names: Latin letters, digits, - and _ (study, work-2).
  The active workspace is shown in the prompt: fryvo[main]>
  Private workspace: its own cookies and logins (not the profile's), no
  history, nothing saved, wiped when FRYVO exits. Prompt: fryvo[private:name]>
  /F SESSION ... still works as the old name for /F WORKSPACE.

Profile
  /F PROFILE[P]                     show your profile: name, language, search engine
  /F PROFILE[P] SET NAME <name>     change the name
  /F PROFILE[P] SET LANG <code>     page language: ru, en, ky, ru-RU (AUTO = system default)
                                    applied immediately; open pages are reloaded
  /F PROFILE[P] LOGOUT              sign out of all sites (clears cookies and cache)

System
  /F STATUS[I]     current workspace, URL, engine and zoom
  /F HELP[H]       this help
  /F VERSION[V]    version
  /F EXIT[X]       close FRYVO"""))
