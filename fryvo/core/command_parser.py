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
import time

from fryvo import __version__
from fryvo.core.ipc import send_ipc
from fryvo.core.search_engines import SearchEngineManager
from fryvo.core.history_manager import HistoryManager
from fryvo.core.bookmarks import BookmarkManager
from fryvo.core.downloads import DownloadManager
from fryvo.core.adblock import (
    DEFAULT_ENABLED,
    SubscriptionStore,
    count_rules_file,
    enabled_from_config,
    user_rules_path,
)
from fryvo.core.memory import MemoryMonitor, format_bytes
from fryvo.core.permissions import (
    feature_names,
    normalize_feature,
    normalize_origin,
)
from fryvo.core.lowram import (
    LOW_RAM_THRESHOLD_BYTES,
    configured_mode,
    low_ram_enabled,
    mode_label,
)
from fryvo.core.cmdparse import parse as parse_vim, ParseError
from fryvo.core.profile import ProfileStore
from fryvo.core.url_detect import looks_like_url, normalize_url
from fryvo.core.vault import (
    DEFAULT_IDLE_TIMEOUT,
    DEFAULT_PASSWORD_LEN,
    VaultCorruptedError,
    VaultError,
    VaultNotFoundError,
    VaultStore,
    WrongPasswordError,
    copy_to_clipboard,
    generate_password,
)
from fryvo.core import colors, player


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
        "S": "SLEEP",  # close window, keep workspace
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
        "F": "FIND",
    }

    BOOKMARK_ALIASES = {
        "A": "ADD",
        "L": "LIST",
        "G": "GO",
        "D": "DEL",
        "C": "CLEAR",
        "X": "EXPORT",
        "I": "IMPORT",
        "R": "RENAME",
    }

    DOWNLOAD_ALIASES = {
        "L": "LIST",
        "C": "CANCEL",
        "O": "OPEN",
        "R": "RETRY",
    }

    VAULT_ALIASES = {
        "I": "INIT",
        "A": "ADD",
        "L": "LIST",
        "G": "GET",
        "C": "COPY",
        "D": "DEL",
        "N": "GEN",
        "P": "PASSWD",
        "K": "LOCK",
        "X": "EXPORT",
        "M": "IMPORT",
        "F": "FILL",
    }

    def __init__(self, session_manager, terminal, config=None):
        self.sm = session_manager
        self.term = terminal
        self.config = config
        self.engines = SearchEngineManager(config)
        self.history = HistoryManager(config)
        self.bookmarks = BookmarkManager()
        self.downloads = DownloadManager()
        self.vault = VaultStore()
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
        try:
            downloads = self.downloads.ordered_entries()
        except Exception:
            downloads = []
        return {
            "workspaces": workspaces,
            "private": private,
            "engines": list(self.engines.engines),
            "aliases": dict(self.engines.aliases),
            "history": history,
            "bookmarks": bookmarks,
            "downloads": downloads,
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

        if cmd_base in [
            "SESSION", "ENGINE", "HISTORY", "BOOKMARK", "DOWNLOAD", "VAULT"
        ]:
            sub_parts = args.split(" ", 1)
            if sub_parts and sub_parts[0]:
                sub_cmd = sub_parts[0].upper()
                alias_table = {
                    "SESSION": self.SESSION_ALIASES,
                    "ENGINE": self.ENGINE_ALIASES,
                    "HISTORY": self.HISTORY_ALIASES,
                    "BOOKMARK": self.BOOKMARK_ALIASES,
                    "DOWNLOAD": self.DOWNLOAD_ALIASES,
                    "VAULT": self.VAULT_ALIASES,
                }[cmd_base]
                sub_cmd = alias_table.get(sub_cmd, sub_cmd)
                sub_args = sub_parts[1] if len(sub_parts) > 1 else ""
                cmd_full = f"{cmd_base}_{sub_cmd}"

        # /fdl cancel|open|retry ... разбирается как подкоманда группы
        # download (при этом /fdl all остаётся аргументом list).
        if cmd_full == "DOWNLOAD_LIST" and sub_args.strip():
            word, _, tail = sub_args.strip().partition(" ")
            mapped = self.DOWNLOAD_ALIASES.get(word.upper(), word.upper())
            if mapped in ("CANCEL", "OPEN", "RETRY"):
                cmd_full = f"DOWNLOAD_{mapped}"
                sub_args = tail.strip()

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
        elif cmd_full == "SESSION_SLEEP":
            self.sm.sleep(sub_args, self.term)
        elif cmd_full == "SESSION_CLOSE":
            name = sub_args.strip()
            sessions = getattr(self.sm, "sessions", None)
            if name and (sessions is None or name in sessions):
                extra = (
                    " Its private session will be wiped."
                    if name in getattr(self.sm, "private", ())
                    else " To close the window without deleting, use /f workspace sleep."
                )
                if not self._confirm(
                    f"Warning: delete workspace '{name}' and its saved state?{extra}"
                ):
                    return self.term.print("Cancelled.")
            self.sm.close(sub_args, self.term)
        elif cmd_full == "ENGINE_LIST":
            self.engines.list_engines(self.term)
        elif cmd_full == "ENGINE_SET":
            self.engines.set_engine(sub_args, self.term)
        elif cmd_full == "ENGINE_ADD":
            self.engines.add_engine(sub_args, self.term)
        elif cmd_full == "ENGINE_DEL":
            name = sub_args.strip()
            engines = getattr(self.engines, "engines", None)
            aliases = getattr(self.engines, "aliases", {}) or {}
            if name and (
                engines is None or name in engines or name in aliases
            ) and not self._confirm(f"Warning: remove search engine '{name}'?"):
                return self.term.print("Cancelled.")
            self.engines.remove_engine(sub_args, self.term)
        elif cmd_full == "HISTORY_LIST":
            self.cmd_history_list(sub_args)
        elif cmd_full == "HISTORY_GO":
            self.cmd_history_go(sub_args)
        elif cmd_full == "HISTORY_CLEAR":
            self.cmd_history_clear(sub_args)
        elif cmd_full == "HISTORY_DEL":
            self.cmd_history_del(sub_args)
        elif cmd_full == "HISTORY_FIND":
            self.cmd_history_find(sub_args)
        elif cmd_full == "BOOKMARK_ADD":
            self.cmd_bookmark_add(sub_args)
        elif cmd_full == "BOOKMARK_LIST":
            self.bookmarks.list(self.term)
        elif cmd_full == "BOOKMARK_GO":
            self.cmd_bookmark_go(sub_args)
        elif cmd_full == "BOOKMARK_DEL":
            self.cmd_bookmark_del(sub_args)
        elif cmd_full == "BOOKMARK_CLEAR":
            if not self._confirm("Warning: delete all bookmarks?"):
                self.term.print("Cancelled.")
            else:
                self.bookmarks.clear(self.term)
        elif cmd_full == "BOOKMARK_EXPORT":
            self.cmd_bookmark_export(sub_args)
        elif cmd_full == "BOOKMARK_IMPORT":
            self.cmd_bookmark_import(sub_args)
        elif cmd_full == "BOOKMARK_RENAME":
            self.cmd_bookmark_rename(sub_args)
        elif cmd_full == "DOWNLOAD":
            self.term.print(
                "Usage: /F DOWNLOAD LIST [all] | CANCEL [number] | "
                "OPEN [number] [folder] | RETRY [number]  (short: /fdl)"
            )
        elif cmd_full == "DOWNLOAD_LIST":
            self.downloads.list(self.term, sub_args)
        elif cmd_full == "DOWNLOAD_CANCEL":
            self.cmd_download_cancel(sub_args)
        elif cmd_full == "DOWNLOAD_OPEN":
            self.cmd_download_open(sub_args)
        elif cmd_full == "DOWNLOAD_RETRY":
            self.cmd_download_retry(sub_args)
        elif cmd_full == "VAULT":
            self.cmd_vault_usage()
        elif cmd_full == "VAULT_INIT":
            self.cmd_vault_init(sub_args)
        elif cmd_full == "VAULT_ADD":
            self.cmd_vault_add(sub_args)
        elif cmd_full == "VAULT_LIST":
            self.cmd_vault_list(sub_args)
        elif cmd_full == "VAULT_GET":
            self.cmd_vault_get(sub_args)
        elif cmd_full == "VAULT_COPY":
            self.cmd_vault_copy(sub_args)
        elif cmd_full == "VAULT_DEL":
            self.cmd_vault_del(sub_args)
        elif cmd_full == "VAULT_GEN":
            self.cmd_vault_gen(sub_args)
        elif cmd_full == "VAULT_PASSWD":
            self.cmd_vault_passwd(sub_args)
        elif cmd_full == "VAULT_LOCK":
            self.cmd_vault_lock(sub_args)
        elif cmd_full == "VAULT_EXPORT":
            self.cmd_vault_export(sub_args)
        elif cmd_full == "VAULT_IMPORT":
            self.cmd_vault_import(sub_args)
        elif cmd_full == "VAULT_FILL":
            self.cmd_vault_fill(sub_args)
        elif cmd_full == "PROFILE":
            self.cmd_profile(sub_args)
        elif cmd_full == "ADBLOCK":
            self.cmd_adblock(sub_args)
        elif cmd_full in ("PERM", "PERMISSIONS"):
            self.cmd_perm(sub_args)
        elif cmd_full == "CLEAR":
            self.cmd_clear(sub_args)
        elif cmd_full in ("RAM", "MEMORY"):
            self.cmd_ram(sub_args)
        elif cmd_full == "LOWRAM":
            self.cmd_lowram(sub_args)
        elif cmd_full == "PLAY":
            self.cmd_play(sub_args)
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

    def _confirm(self, question):
        """Спросить подтверждение перед удалением важных данных.

        Terminal в CLI реализует confirm(); заглушки в тестах и старые
        реализации могут его не иметь - тогда используем обычный input().
        При EOF/Ctrl+C/недоступном вводе действие отменяется (безопасно).
        """
        confirmer = getattr(self.term, "confirm", None)
        try:
            if confirmer is not None:
                return bool(confirmer(question))
            answer = input(f"{question} [y/N]: ")
        except (EOFError, KeyboardInterrupt, OSError):
            return False
        return answer.strip().lower() in ("y", "yes", "да", "д")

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
            if not self._confirm("Warning: clear history for all workspaces?"):
                return self.term.print("Cancelled.")
            self.history.clear_all(self.term)
        elif arg:
            # История любого пространства по имени, в том числе уже закрытого
            if arg in self.sm.private:
                self.term.print("Private workspaces keep no history.")
            elif arg not in self.sm.sessions and arg not in self.history.load_data():
                self.term.print(f"No workspace or history named '{arg}'.")
            else:
                if not self._confirm(f"Warning: clear history for workspace '{arg}'?"):
                    return self.term.print("Cancelled.")
                self.history.clear(arg, self.term)
        elif not self._private_no_history():
            ws = self.sm.active_session
            if not self._confirm(f"Warning: clear history for workspace '{ws}'?"):
                return self.term.print("Cancelled.")
            self.history.clear(ws, self.term)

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
        if not self._confirm(
            f"Warning: delete history entry #{index} from workspace '{ws}'?"
        ):
            return self.term.print("Cancelled.")
        self.history.delete_entry(ws, index, self.term)

    def cmd_history_find(self, args):
        if self._private_no_history():
            return
        raw = (args or "").strip()
        usage = "Usage: /F HISTORY FIND [--all] <text>"
        if not raw:
            return self.term.print(usage)
        all_workspaces = False
        if raw.lower().startswith("--all") and (
            len(raw) == 5 or raw[5].isspace()
        ):
            all_workspaces = True
            raw = raw[5:].strip()
        if not raw:
            return self.term.print(usage)
        results = self.history.search(
            self.sm.active_session, raw, all_workspaces=all_workspaces
        )
        if not results:
            scope = "all workspaces" if all_workspaces else (
                f"workspace '{self.sm.active_session}'"
            )
            return self.term.print(f"No history matches '{raw}' in {scope}.")
        if all_workspaces:
            self.term.print(
                f"History matches for '{raw}' across all workspaces "
                f"({len(results)}, most recent first):\n"
            )
            for index, name, url in results:
                self.term.print(f"  [{name}] #{index:<3}  {url}")
        else:
            self.term.print(
                f"History matches for '{raw}' in workspace "
                f"'{self.sm.active_session}' ({len(results)}, most recent first):\n"
            )
            for index, _name, url in results:
                self.term.print(f"  {index:>3}  {url}")

    def cmd_bookmark_rename(self, args):
        raw = (args or "").strip()
        usage = "Usage: /F BOOKMARK RENAME <number> <title>"
        parts = raw.split(None, 1)
        if len(parts) < 2 or not parts[0].isdigit():
            return self.term.print(usage)
        try:
            index = int(parts[0])
        except ValueError:
            return self.term.print(usage)
        title = parts[1].strip()
        if not title:
            return self.term.print(usage)
        self.bookmarks.rename(index, title, self.term)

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
        if self.bookmarks.get_url(index) is None:
            return self.bookmarks.delete(index, self.term)
        if not self._confirm(f"Warning: delete bookmark #{index}?"):
            return self.term.print("Cancelled.")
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

    # ---------- зашифрованное хранилище паролей ----------
    def _read_secret(self, prompt):
        reader = getattr(self.term, "read_secret", None)
        if reader is not None:
            return reader(prompt)
        import getpass
        try:
            return getpass.getpass(prompt)
        except (EOFError, KeyboardInterrupt):
            return None

    def _vault_timeout(self):
        if self.config is not None:
            value = self.config.data.get("vault_timeout", DEFAULT_IDLE_TIMEOUT)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return value
        return DEFAULT_IDLE_TIMEOUT

    def _get_vault(self):
        vault = self.vault
        if vault.unlocked and vault.is_idle(self._vault_timeout()):
            vault.lock()
            self.term.print("Vault locked (idle timeout).")
        return vault

    def _vault_unlocked(self):
        vault = self._get_vault()
        if not vault.exists():
            self.term.print("Vault is not initialized. Run: /F VAULT INIT")
            return None
        if vault.unlocked:
            vault.touch()
            return vault
        master = self._read_secret("Vault master password: ")
        if master is None:
            self.term.print("Cancelled.")
            return None
        try:
            vault.unlock(master)
        except WrongPasswordError:
            self.term.print("Error: wrong master password.")
            return None
        except VaultCorruptedError:
            self.term.print("Error: vault file is damaged or unreadable.")
            return None
        except VaultError as e:
            self.term.print(f"Error: {e}")
            return None
        return vault

    def cmd_vault_usage(self):
        self.term.print(
            "Usage: /F VAULT <command>  (shortcuts: i a l g c d n p k x m)\n"
            "  init                    create a new encrypted vault\n"
            "  add <site> [login]      add/update an entry (password hidden)\n"
            "  list                    list sites and logins (no passwords)\n"
            "  get <site>              show the password for a site\n"
            "  copy <site>             copy the password to the clipboard\n"
            "  del <site>              delete an entry\n"
            "  gen [length]            generate a strong password\n"
            "  passwd                  change the master password\n"
            "  lock                    lock the vault in this CLI\n"
            "  export [file]           save an encrypted vault backup\n"
            "  import <file>           merge another encrypted vault\n"
            "  fill [site|url]         fill login/password on the current page\n"
            "Shortcuts: f i a l g c d n p k x m"
        )

    def cmd_vault_init(self, args):
        if (args or "").strip():
            return self.term.print("Usage: /F VAULT INIT")
        vault = self._get_vault()
        if vault.exists():
            return self.term.print("Vault already exists. Use /F VAULT PASSWD to change the master password.")
        first = self._read_secret("New master password: ")
        if first is None:
            return self.term.print("Cancelled.")
        second = self._read_secret("Repeat master password: ")
        if second is None:
            return self.term.print("Cancelled.")
        if first != second:
            return self.term.print("Error: passwords do not match.")
        try:
            vault.init(first)
        except VaultError as e:
            return self.term.print(f"Error: {e}")
        self.term.print(
            "Vault created. Master password is not stored anywhere - "
            "if you forget it, the vault cannot be recovered.\n"
            "Use /F VAULT ADD <site> [login] to save a password."
        )

    def cmd_vault_add(self, args):
        raw = (args or "").strip()
        if not raw:
            return self.term.print("Usage: /F VAULT ADD <site> [login]")
        parts = raw.split(None, 1)
        site = parts[0]
        login = parts[1].strip() if len(parts) > 1 else ""
        vault = self._vault_unlocked()
        if vault is None:
            return
        password = self._read_secret(f"Password for {site}: ")
        if password is None:
            return self.term.print("Cancelled.")
        if password == "":
            return self.term.print("Error: empty password.")
        confirm = self._read_secret("Repeat password: ")
        if confirm is None:
            return self.term.print("Cancelled.")
        if password != confirm:
            return self.term.print("Error: passwords do not match.")
        try:
            added = vault.add(site, login, password)
        except VaultError as e:
            return self.term.print(f"Error: {e}")
        action = "Added" if added else "Updated"
        suffix = f" (login: {login})" if login else ""
        self.term.print(f"{action} vault entry for {site}{suffix}.")

    def cmd_vault_list(self, args):
        if (args or "").strip():
            return self.term.print("Usage: /F VAULT LIST")
        vault = self._vault_unlocked()
        if vault is None:
            return
        entries = vault.entries()
        if not entries:
            return self.term.print("Vault is empty.")
        self.term.print(f"Vault entries ({len(entries)}):\n")
        for index, entry in enumerate(entries, 1):
            login = entry.get("login") or "-"
            url = f"  [{entry['url']}]" if entry.get("url") else ""
            self.term.print(f"  {index:>3}  {entry['site']} — {login}{url}")

    def _vault_entry(self, args, usage):
        raw = (args or "").strip()
        if not raw:
            self.term.print(usage)
            return None, None
        if " " in raw:
            self.term.print(usage)
            return None, None
        vault = self._vault_unlocked()
        if vault is None:
            return None, None
        entry = vault.get(raw)
        if entry is None:
            self.term.print(f"No vault entry for '{raw}'.")
            return None, None
        return vault, entry

    def cmd_vault_get(self, args):
        _vault, entry = self._vault_entry(args, "Usage: /F VAULT GET <site>")
        if entry is None:
            return
        label = f"{entry['site']} ({entry['login']})" if entry.get("login") else entry["site"]
        self.term.print(f"Password for {label}: {entry['password']}")

    def cmd_vault_copy(self, args):
        _vault, entry = self._vault_entry(args, "Usage: /F VAULT COPY <site>")
        if entry is None:
            return
        if copy_to_clipboard(entry["password"]):
            self.term.print("Password copied to the clipboard.")
        else:
            self.term.print(
                "Error: no clipboard tool found (install wl-clipboard, xclip or xsel)."
            )

    def cmd_vault_del(self, args):
        raw = (args or "").strip()
        if not raw or " " in raw:
            return self.term.print("Usage: /F VAULT DEL <site>")
        if not self._confirm(f"Warning: delete vault entry for '{raw}'?"):
            return self.term.print("Cancelled.")
        vault = self._vault_unlocked()
        if vault is None:
            return
        removed = vault.delete(raw)
        if removed is None:
            return self.term.print(f"No vault entry for '{raw}'.")
        self.term.print(f"Deleted vault entry for {removed['site']}.")

    def cmd_vault_gen(self, args):
        raw = (args or "").strip()
        if raw:
            try:
                length = int(raw)
            except ValueError:
                return self.term.print("Usage: /F VAULT GEN [length]")
        else:
            length = DEFAULT_PASSWORD_LEN
        self.term.print(
            f"Generated password (not saved): {generate_password(length)}"
        )

    def cmd_vault_passwd(self, args):
        if (args or "").strip():
            return self.term.print("Usage: /F VAULT PASSWD")
        vault = self._vault_unlocked()
        if vault is None:
            return
        first = self._read_secret("New master password: ")
        if first is None:
            return self.term.print("Cancelled.")
        second = self._read_secret("Repeat new master password: ")
        if second is None:
            return self.term.print("Cancelled.")
        if first != second:
            return self.term.print("Error: passwords do not match.")
        try:
            vault.change_master(first)
        except VaultError as e:
            return self.term.print(f"Error: {e}")
        self.term.print("Master password changed; vault re-encrypted.")

    def cmd_vault_lock(self, args):
        if (args or "").strip():
            return self.term.print("Usage: /F VAULT LOCK")
        self.vault.lock()
        self.term.print("Vault locked.")

    def cmd_vault_export(self, args):
        path = (args or "").strip() or "~/fryvo-vault-backup.json"
        vault = self._get_vault()
        if not vault.exists():
            return self.term.print("Vault is not initialized.")
        try:
            target = vault.export_to(path)
        except (VaultError, OSError) as e:
            return self.term.print(f"Error: failed to export vault: {e}")
        self.term.print(
            f"Encrypted vault backup written to {target}.\n"
            "It is still protected by the master password."
        )

    def cmd_vault_import(self, args):
        path = (args or "").strip()
        if not path:
            return self.term.print("Usage: /F VAULT IMPORT <file>")
        vault = self._vault_unlocked()
        if vault is None:
            return
        master = self._read_secret(f"Master password of {path}: ")
        if master is None:
            return self.term.print("Cancelled.")
        try:
            added, updated = vault.import_from(path, master)
        except WrongPasswordError:
            return self.term.print("Error: wrong master password for the imported file.")
        except (VaultCorruptedError, VaultNotFoundError) as e:
            return self.term.print(f"Error: {e}")
        except (VaultError, OSError) as e:
            return self.term.print(f"Error: {e}")
        self.term.print(f"Imported vault: {added} added, {updated} updated.")

    def cmd_vault_fill(self, args):
        raw = (args or "").strip()
        vault = self._vault_unlocked()
        if vault is None:
            return None
        page_url = ""
        if not raw:
            res = send_ipc({"action": "get_sessions_info"})
            if res.get("status") == "ok":
                for session in res.get("sessions", []):
                    if session.get("name") == self.sm.active_session:
                        url = session.get("url", "")
                        if url and url not in ("New Tab", "about:blank"):
                            page_url = url
                        break
            if not page_url:
                return self.term.print(
                    "No open page to fill. Open a site or use /F VAULT FILL <site|url>."
                )
            target = page_url
        else:
            target = raw
        entries = vault.find_for_url(target)
        if not entries:
            return self.term.print(
                f"No vault entry matches '{target}'."
            )
        entry = entries[0]
        res = send_ipc({
            "action": "autofill",
            "session": self.sm.active_session,
            "login": entry.get("login", ""),
            "password": entry.get("password", ""),
        })
        if res.get("status") != "ok":
            return self.term.print(f"Browser Error: {res.get('msg')}")
        user_ok = bool(res.get("user"))
        pass_ok = bool(res.get("pass"))
        if not user_ok and not pass_ok:
            return self.term.print(
                "No login form found on the current page. "
                "Credentials were not submitted."
            )
        filled = []
        if user_ok:
            filled.append("login")
        if pass_ok:
            filled.append("password")
        message = f"Filled {' and '.join(filled)} for {entry['site']}."
        if len(entries) > 1:
            message += (
                f" ({len(entries)} matching entries; used '{entry['site']}'; "
                "specify a site to choose another.)"
            )
        self.term.print(message)
        return None

    def cmd_clear(self, args):
        parts = (args or "").split()
        if not parts:
            return self.term.print(
                "Usage: /F CLEAR CACHE | COOKIES [origin] | SITE <origin> | ALL"
            )
        action = parts[0].upper()
        if action == "CACHE" and len(parts) == 1:
            res = send_ipc({"action": "clear_cache"})
            if res.get("status") != "ok":
                return self.term.print(f"Browser Error: {res.get('msg')}")
            return self.term.print("HTTP cache cleared.")

        if action == "COOKIES" and len(parts) <= 2:
            origin = None
            if len(parts) == 2:
                origin = normalize_origin(parts[1])
                if origin is None:
                    return self.term.print("Error: invalid origin.")
            if origin is None and not self._confirm(
                "Warning: clear cookies of all sites?"
            ):
                return self.term.print("Cancelled.")
            res = send_ipc({"action": "clear_cookies", "origin": origin})
            if res.get("status") != "ok":
                return self.term.print(f"Browser Error: {res.get('msg')}")
            if origin is None:
                return self.term.print("All cookies cleared.")
            pages = res.get("pages", 0)
            if pages == 0:
                self.term.print(
                    f"No open page for {origin}; open the site and run the command again."
                )
            else:
                self.term.print(
                    f"Cookies for {origin} cleared on {pages} open page(s). "
                    "HttpOnly cookies are removed by /f profile logout or /f clear cookies."
                )
            return

        if action == "SITE" and len(parts) == 2:
            origin = normalize_origin(parts[1])
            if origin is None:
                return self.term.print("Error: invalid origin.")
            if not self._confirm(
                f"Warning: clear cookies and local storage for {origin}?"
            ):
                return self.term.print("Cancelled.")
            res = send_ipc({"action": "clear_site_data", "origin": origin})
            if res.get("status") != "ok":
                return self.term.print(f"Browser Error: {res.get('msg')}")
            pages = res.get("pages", 0)
            if pages == 0:
                return self.term.print(
                    f"No open page for {origin}; open the site and run the command again."
                )
            return self.term.print(
                f"Site data for {origin} cleared on {pages} open page(s). "
                "Reload the page. HttpOnly cookies are removed by /f profile logout."
            )

        if action == "ALL" and len(parts) == 1:
            if not self._confirm(
                "Warning: clear cache, cookies and local storage of all sites?"
            ):
                return self.term.print("Cancelled.")
            res = send_ipc({"action": "clear_logins"})
            cache = send_ipc({"action": "clear_cache"})
            if res.get("status") != "ok" or cache.get("status") != "ok":
                return self.term.print(
                    f"Browser Error: {res.get('msg') or cache.get('msg')}"
                )
            return self.term.print(
                "Cache, cookies and local storage cleared. Reload open pages."
            )

        self.term.print(
            "Usage: /F CLEAR CACHE | COOKIES [origin] | SITE <origin> | ALL"
        )
        return None

    def cmd_download_cancel(self, args):
        usage = "Usage: /F DOWNLOAD CANCEL [number]"
        parts = (args or "").split()
        if len(parts) > 1:
            return self.term.print(usage)
        if not parts:
            entry = self.downloads.latest_active()
            if entry is None:
                return self.term.print("No active downloads.")
        else:
            if not parts[0].isdigit():
                return self.term.print(usage)
            entry = self.downloads.entry_at(parts[0])
            if entry is None:
                return self.term.print(f"No download #{parts[0]}.")
        res = send_ipc({
            "action": "cancel_download",
            "path": entry.get("file", ""),
            "url": entry.get("url", ""),
        })
        if res.get("status") != "ok":
            return self.term.print(f"Browser Error: {res.get('msg')}")
        if not res.get("canceled"):
            return self.term.print(
                f"Download #{parts[0] if parts else 1} is not active."
            )
        self.term.print(f"Cancelled download: {entry.get('file', '')}")

    def cmd_download_open(self, args):
        usage = "Usage: /F DOWNLOAD OPEN [number] [folder]"
        parts = (args or "").split()
        folder = False
        if parts and parts[-1].lower() == "folder":
            folder = True
            parts = parts[:-1]
        if len(parts) > 1 or (parts and not parts[0].isdigit()):
            return self.term.print(usage)
        if not parts:
            entry = self.downloads.entry_at(1)
            if entry is None:
                return self.term.print("No downloads.")
        else:
            entry = self.downloads.entry_at(parts[0])
            if entry is None:
                return self.term.print(f"No download #{parts[0]}.")
        path = entry.get("file", "")
        if not path:
            return self.term.print("Download has no file path.")
        try:
            target = self.downloads.open_file(path, folder=folder)
        except FileNotFoundError:
            return self.term.print(f"File not found: {path}")
        except OSError as exc:
            return self.term.print(f"Error: {exc}")
        self.term.print(f"Opened: {target}")

    def cmd_download_retry(self, args):
        usage = "Usage: /F DOWNLOAD RETRY [number]"
        parts = (args or "").split()
        if len(parts) > 1 or (parts and not parts[0].isdigit()):
            return self.term.print(usage)
        if not parts:
            entry = self.downloads.entry_at(1)
            if entry is None:
                return self.term.print("No downloads.")
        else:
            entry = self.downloads.entry_at(parts[0])
            if entry is None:
                return self.term.print(f"No download #{parts[0]}.")
        url = entry.get("url", "")
        if not url.lower().startswith(("http://", "https://")):
            return self.term.print("Download has no http(s) URL to retry.")
        self.term.print(f"Retrying download from {url}...")
        self.cmd_go(url, record=False)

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
            if not self._confirm(
                "Warning: sign out of all sites and clear cookies, cache and "
                "local storage of the shared profile?"
            ):
                return self.term.print("Cancelled.")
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

    def _adblock_reload_after_subscription_change(self):
        res = send_ipc({"action": "adblock_reload"})
        if res.get("status") == "ok":
            self.term.print(
                f"Ad block rules reloaded: {res.get('rules', 0)} rule(s)."
            )
        else:
            self.term.print(
                "Daemon is not running; subscription changes will apply "
                "on the next start."
            )

    def _cmd_adblock_sub(self, args):
        raw = (args or "").strip()
        parts = raw.split()
        action = parts[0].upper() if parts else "LIST"
        aliases = {
            "L": "LIST",
            "A": "ADD",
            "U": "UPDATE",
            "D": "DEL",
            "R": "REMOVE",
        }
        action = aliases.get(action, action)
        usage = (
            "Usage: /F ADBLOCK SUB [LIST | ADD <url|file> [name] | "
            "UPDATE [name] | DEL <name>]"
        )
        store = SubscriptionStore()

        if action in ("LIST", "STATUS"):
            if len(parts) > 1:
                return self.term.print(usage)
            entries = store.entries()
            if not entries:
                return self.term.print("No adblock subscriptions.")
            self.term.print(f"Adblock subscriptions ({len(entries)}):\n")
            for entry in entries:
                path = entry["file"]
                rules = count_rules_file(path) if os.path.isfile(path) else "missing"
                updated = entry.get("updated", 0)
                when = (
                    time.strftime("%Y-%m-%d", time.localtime(updated))
                    if updated
                    else "?"
                )
                self.term.print(
                    f"  {entry['name']}  rules={rules}  updated={when}  "
                    f"{entry['source']}"
                )
            return

        if action == "ADD":
            if len(parts) not in (2, 3):
                return self.term.print(usage)
            source = parts[1]
            name = parts[2] if len(parts) == 3 else None
            try:
                entry = store.add(source, name)
            except (OSError, ValueError) as exc:
                return self.term.print(f"Error: failed to add subscription: {exc}")
            rules = count_rules_file(entry["file"])
            self.term.print(
                f"Added subscription '{entry['name']}' ({rules} rule(s)) "
                f"from {entry['source']}."
            )
            self._adblock_reload_after_subscription_change()
            return

        if action == "UPDATE":
            if len(parts) > 2:
                return self.term.print(usage)
            name = parts[1] if len(parts) == 2 else None
            try:
                results = store.update(name)
            except (OSError, ValueError) as exc:
                return self.term.print(f"Error: {exc}")
            if not results:
                return self.term.print("No adblock subscriptions.")
            updated = 0
            for sub_name, ok, error in results:
                if ok:
                    updated += 1
                    self.term.print(f"Updated subscription '{sub_name}'.")
                else:
                    self.term.print(
                        f"Failed to update '{sub_name}': {error}"
                    )
            if updated:
                self._adblock_reload_after_subscription_change()
            return

        if action in ("DEL", "REMOVE"):
            if len(parts) != 2:
                return self.term.print(usage)
            removed = store.remove(parts[1])
            if removed is None:
                return self.term.print(
                    f"No subscription '{parts[1]}'."
                )
            self.term.print(f"Removed subscription '{removed['name']}'.")
            self._adblock_reload_after_subscription_change()
            return

        self.term.print(usage)

    def cmd_adblock(self, args):
        raw = (args or "").strip()
        head, _, tail = raw.partition(" ")
        if head.upper() in (
            "SUB",
            "SUBS",
            "SUBSCRIPTION",
            "SUBSCRIPTIONS",
        ):
            return self._cmd_adblock_sub(tail)
        arg = raw.upper()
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
                "Usage: /F ADBLOCK [ON|OFF|STATUS|RELOAD|SUB ...]"
            )

        res = send_ipc({"action": "adblock_status"})
        if res.get("status") == "ok":
            enabled = bool(res.get("enabled"))
            blocked = res.get("blocked", 0)
            rules = res.get("rules", 0)
            subscriptions = res.get("subscriptions", 0)
            self.term.print(
                f"Ad blocking: {'on' if enabled else 'off'}\n"
                f"Blocked this session: {blocked}\n"
                f"Rules: {rules}\n"
                f"Subscriptions: {subscriptions}\n"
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

    def _perm_usage(self):
        self.term.print(
            "Usage: /F PERM [LIST | ALLOW|DENY <origin> <feature> | CLEAR [origin]]\n"
            "Features: " + ", ".join(feature_names()) + "\n"
            "Example: /F PERM ALLOW https://meet.example media-audio-video\n"
            "Default: every site request is denied. Private workspaces keep\n"
            "permissions in memory until the session is closed."
        )

    def cmd_perm(self, args):
        parts = (args or "").split()
        if not parts or parts[0].upper() in ("LIST", "L", "STATUS"):
            if len(parts) > 1:
                return self._perm_usage()
            res = send_ipc({
                "action": "list_permissions",
                "session": self.sm.active_session,
                "private": self.sm.is_private(self.sm.active_session),
            })
            if res.get("status") != "ok":
                return self.term.print(
                    f"Browser Error: {res.get('msg')}"
                )
            entries = res.get("permissions", [])
            if not entries:
                return self.term.print("No site permissions saved.")
            self.term.print(
                "Site permissions:\n"
            )
            for entry in entries:
                state = "allow" if entry.get("allowed") else "deny"
                self.term.print(
                    f"  {state:<5}  {entry.get('feature')}  {entry.get('origin')}"
                )
            return

        action = parts[0].upper()
        if action == "CLEAR":
            if len(parts) > 2:
                return self._perm_usage()
            origin = parts[1] if len(parts) == 2 else None
            if origin is not None:
                origin = normalize_origin(origin)
                if origin is None:
                    return self.term.print("Error: invalid origin.")
            if origin is None and not self._confirm(
                "Warning: clear all saved site permissions?"
            ):
                return self.term.print("Cancelled.")
            res = send_ipc({
                "action": "clear_permissions",
                "session": self.sm.active_session,
                "private": self.sm.is_private(self.sm.active_session),
                "origin": origin,
            })
            if res.get("status") != "ok":
                return self.term.print(f"Browser Error: {res.get('msg')}")
            self.term.print(
                f"Cleared {res.get('removed', 0)} permission(s)."
            )
            return

        if action not in ("ALLOW", "DENY") or len(parts) != 3:
            return self._perm_usage()
        origin = normalize_origin(parts[1])
        feature = normalize_feature(parts[2])
        if origin is None:
            return self.term.print("Error: invalid origin.")
        if feature is None:
            return self.term.print(
                f"Error: unknown permission feature '{parts[2]}'.\n"
                "Features: " + ", ".join(feature_names())
            )
        allowed = action == "ALLOW"
        res = send_ipc({
            "action": "set_permission",
            "session": self.sm.active_session,
            "private": self.sm.is_private(self.sm.active_session),
            "origin": origin,
            "feature": feature,
            "allowed": allowed,
        })
        if res.get("status") != "ok":
            return self.term.print(f"Browser Error: {res.get('msg')}")
        scope = " for this private session" if res.get("private") else ""
        self.term.print(
            f"Permission {'allowed' if allowed else 'denied'}: "
            f"{res.get('feature', parts[2])} for {res.get('origin', origin)}{scope}."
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
        lines.append(self._low_ram_line())
        self.term.print("\n".join(lines))

    def _low_ram_line(self):
        mode = configured_mode(self.config)
        active = low_ram_enabled(self.config)
        threshold = format_bytes(LOW_RAM_THRESHOLD_BYTES)
        return (
            f"Low-RAM mode: {'on' if active else 'off'} "
            f"(configured: {mode_label(mode)}, auto <= {threshold})"
        )

    def cmd_play(self, args):
        try:
            url, quality = player.parse_request(args)
        except ValueError as exc:
            return self.term.print(str(exc))
        try:
            player.launch(url, quality)
        except player.PlayerError as exc:
            return self.term.print(f"Player Error: {exc}")
        label = "audio only" if quality == "audio" else f"{quality}p"
        self.term.print(
            f"Playing in mpv ({label}) in the background. "
            "The browser workspace is untouched."
        )

    def cmd_lowram(self, args):
        arg = (args or "").strip().lower()
        if arg in ("", "status"):
            self.term.print(self._low_ram_line())
            self.term.print(
                "Low-RAM mode unloads hidden workspace pages completely and "
                "tightens Chromium memory limits.\n"
                "Change: /f lowram on|off|auto (restart the daemon: /f exit, "
                "then open a page)."
            )
            return
        if arg not in ("on", "off", "auto"):
            return self.term.print("Usage: /F LOWRAM [ON|OFF|AUTO|STATUS]")
        if self.config is not None:
            value = True if arg == "on" else False if arg == "off" else "auto"
            with self.config.transaction():
                self.config.data["low_ram"] = value
        active = low_ram_enabled(self.config)
        self.term.print(
            f"Low-RAM mode configured: {arg} "
            f"(effective now: {'on' if active else 'off'}).\n"
            "Restart the daemon to apply: /f exit, then open a page."
        )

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
        text += f"\n  Low-RAM:   {'on' if low_ram_enabled(self.config) else 'off'}"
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
  Window hotkeys: F5/Ctrl+R reload, Alt+Left/Alt+Right back/forward.
  How it works: the QtWebEngine daemon opens pages in the active workspace.
  Only successful loads are written to history; Back/Forward do not create
  duplicates. A hidden workspace page is discarded from RAM and restored
  when shown again.

MEDIA (LIGHTWEIGHT YOUTUBE)
  /f play[p] [audio|480|720|1080] <url>  play a URL in external mpv
  How it works: starts mpv (with yt-dlp) in its own background process;
  default is 480p H.264/AVC, which uses far less RAM than a Chromium
  YouTube tab and does not touch browser workspaces. Requires mpv and
  yt-dlp (e.g. sudo apt install mpv yt-dlp). audio plays sound only.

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
  /f history[y] find[f] [--all] <text>  search URLs (case-insensitive);
                                     --all searches every workspace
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
  /f bookmark[k] rename[r] <n> <title> change the title of a bookmark
  How it works: bookmarks are stored and read only by the CLI (JSON on
  disk), so the browser daemon spends no RAM on them; go uses normal
  navigation and records the visit in the workspace history. export and
  import round-trip the same JSON format, so a file can be moved to
  another machine.

PASSWORDS (ENCRYPTED VAULT)
  Encrypted local vault in ~/.local/share/fryvo/vault/vault.json.
  Master password is never stored; scrypt derives the key and
  AES-256-GCM encrypts the whole payload (sites, logins, passwords).
  Passwords and the master password are typed hidden and are not added
  to the CLI history. The vault is CLI-only and costs the daemon no RAM.
  /f vault init                       create the vault
  /f vault add <site> [login]         add/update (password asked hidden)
  /f vault list                       list sites and logins (no passwords)
  /f vault get <site>                 show the password
  /f vault copy <site>                copy password to clipboard
  /f vault del <site>                 delete an entry
  /f vault gen [length]               generate a strong password
  /f vault passwd                     change master password
  /f vault lock                       lock the vault in this CLI
  /f vault export [file]              write an encrypted backup
  /f vault import <file>              merge another encrypted vault
  /f vault fill [site|url]            fill login/password on the active page
  Shortcuts: f i a l g c d n p k x m (e.g. /f vault a site login).
  Idle timeout: config.json "vault_timeout" seconds (default 300, 0 = off).
  fill matches the current page host (or the given site/URL) against vault
  entries and injects login/password into the page form; it never submits.

DOWNLOADS
  Files saved by the browser, newest first, one list for all workspaces.
  /f download[d] list[l] [all]  show recent downloads with their state,
                                size on disk and source URL (short: /fdl,
                                /fdl all shows everything)
  /f download[d] cancel[c] [number]  cancel an active download (default:
                                the newest active one)
  /f download[d] open[o] [number] [folder]  open the file or its folder
  /f download[d] retry[r] [number]  navigate to the source URL again
  Shortcuts: l c o r, e.g. /fdl c 2, /fdl o 1 folder.
  How it works: the daemon records every download into downloads.json
  with its URL and final state (done, cancelled, interrupted); the list
  shows the file size while the file is on disk and marks missing files.
  The last 500 entries are kept. Numbers match the /fdl list (1 = newest).
  cancel talks to the daemon's active QWebEngineDownloadRequest; open uses
  the system opener (xdg-open/gio) without a shell. Downloads made in
  private workspaces are saved to disk but not added to this list.

WORKSPACES
  A named browser window with its own page and history.
  /f workspace[w] create[c] <name> [private]  create, e.g. /fwc study
  /f workspace[w] private[p] [name]           create private, e.g. /fwp
  /f workspace[w] list[l]                     list workspaces
  /f workspace[w] use[u] <name>               switch/focus workspace
  /f workspace[w] close[d] <name>             delete workspace (asks confirm)
  /f workspace[w] sleep[s] <name>             close window, keep workspace
  Names: Latin letters, digits, - and _ (study, work-2).
  How it works: all normal workspaces share cookies and logins (one
  profile); private workspaces have their own in-memory cookies, keep no
  history and are wiped when FRYVO exits. The active workspace is shown in
  the prompt: fryvo[main]> or fryvo[private:name]>.
  /f workspace sleep closes the window but keeps the workspace in the list
  (saved URL/zoom/mute and private session stay); /f workspace use wakes it.
  /f workspace close deletes the workspace and asks for confirmation.
  Closing a normal workspace window puts it to sleep just like sleep above;
  closing a private workspace window wipes its cookies/cache immediately.
  Destructive commands (profile logout, workspace close, engine removal,
  history/bookmark clear, bookmark/vault/history deletion) ask for y/N
  confirmation; anything other than y/yes/да is treated as No.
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

SITE PERMISSIONS
  /f perm [list]                          show saved permissions
  /f perm allow <origin> <feature>        allow camera/microphone/etc.
  /f perm deny <origin> <feature>         deny a feature explicitly
  /f perm clear [origin]                  forget saved permissions
  Features: media-audio, media-video, media-audio-video, geolocation,
  notifications, clipboard, mouse-lock, local-fonts, desktop-video,
  desktop-audio, desktop-audio-video.
  How it works: sites must be allowed explicitly; every other request is
  denied. Permissions for normal workspaces are saved in
  ~/.config/fryvo/permissions.json and matched by origin (scheme://host).
  Private workspaces keep permissions only in memory until closed.
  Example: /f perm allow https://meet.example media-audio-video

SITE DATA
  /f clear cache              clear HTTP cache of all profiles
  /f clear cookies            clear all cookies (asks confirmation)
  /f clear cookies <origin>   clear non-HttpOnly cookies of one open origin
  /f clear site <origin>      clear cookies and local storage of an origin
  /f clear all                clear cache, cookies and local storage
  How it works: cache and all-cookie clearing use QtWebEngine's profile
  APIs. Per-origin clearing runs in open pages of that origin and removes
  document.cookie, localStorage, sessionStorage, Cache Storage and
  IndexedDB; HttpOnly cookies require /f clear cookies or /f profile logout.

AD BLOCKING
  /f adblock[a] [on|off|status|reload]
                    enable/disable the blocker, show session statistics
                    or reload the optional user list and subscriptions
  /f adblock[a] sub [list]           show lightweight subscriptions
  /f adblock[a] sub add <url|file> [name]  add and fetch a subscription
  /f adblock[a] sub update [name]    refresh one or all subscriptions
  /f adblock[a] sub del <name>       remove a subscription and its cache
  Shortcuts: l a u d r (e.g. /fa sub a https://example/list.txt).
  How it works: the daemon intercepts network requests in QtWebEngine and
  blocks known ad/tracker domains and ad paths before they are downloaded,
  so blocked banners cost no RAM. The built-in list covers major ad
  networks; an optional ~/.config/fryvo/adblock.txt adds one domain or
  /path/ per line (# starts a comment), plus @@domain or @@/path/
  exceptions. Lightweight subscriptions are fetched by the CLI (http/https
  or a local file, up to 2 MiB) into local cache files listed in
  adblock_subscriptions.json; the daemon reads only those files and never
  downloads anything. Lists support domains, hosts lines, ||domain^,
  /path/ fragments, @@ exceptions and ignore cosmetic ## rules/$options.
  The setting is saved in config.json and works in private workspaces too.
  Top-level page navigation is never blocked.

MEMORY
  /f ram [on|off|status]   show FRYVO/system RAM or toggle the prompt
                           indicator (also /f memory)
  /f lowram [on|off|auto|status]  low-RAM mode for weak machines (1 GB)
  How it works: the indicator after the workspace name, e.g.
  fryvo[main] RAM 312M>, sums PSS of the daemon and its QtWebEngineProcess
  children from /proc (shared pages are counted once; RSS is the fallback
  if smaps_rollup is unavailable); the color reflects free system memory
  (green, yellow below 20%, red below 10%). /f status shows the same
  details. Values are cached for one second.
  Low-RAM mode turns on automatically on machines with <= 1.5 GB RAM
  (config.json "low_ram": auto/true/false, env FRYVO_LOW_RAM overrides).
  It limits the JS heap to 384 MB, shrinks disk/media caches, disables
  bfcache/prefetch/spare renderer, fully destroys the page of a hidden
  workspace after 2 seconds (renderer process exits; URL/zoom/mute are
  restored on wake) and runs a memory watchdog that unloads sleeping
  workspaces when free RAM drops below 10%. Restart the daemon to apply.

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
