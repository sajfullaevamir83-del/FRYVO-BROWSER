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
from urllib.parse import quote

# Имена движков попадают в команды и конфиг - только безопасный набор.
_ENGINE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class SearchEngineManager:
    """
    Хранит список поисковиков и текущий выбранный (используется командой
    /F SEARCH). URL-шаблон каждого движка должен содержать плейсхолдер
    {q}, куда подставляется URL-encoded запрос.

    Пресеты (google/duckduckgo/bing/yandex) всегда доступны и не
    сохраняются в конфиг - только добавленные пользователем движки и
    текущий выбор персистентны.
    """

    PRESETS = {
        "google": "https://www.google.com/search?q={q}",
        "duckduckgo": "https://duckduckgo.com/?q={q}",
        "bing": "https://www.bing.com/search?q={q}",
        "yandex": "https://yandex.com/search/?text={q}",
    }

    # Короткие алиасы для удобства /F ENGINE SET ddg
    ALIASES = {
        "ddg": "duckduckgo",
        "g": "google",
        "b": "bing",
        "y": "yandex",
    }

    def __init__(self, config=None):
        self.config = config
        self.engines = dict(self.PRESETS)
        self.aliases = dict(self.ALIASES)
        self.current = "google"
        self._load_from_config()

    def _load_from_config(self):
        self.engines = dict(self.PRESETS)
        self.aliases = dict(self.ALIASES)
        self.current = "google"
        if self.config is None:
            return
        eng_cfg = self.config.data.get("engines", {})
        if not isinstance(eng_cfg, dict):
            eng_cfg = {}
        # Удалённые пресеты: без этого список снова подставлял их с диска.
        deleted = eng_cfg.get("deleted", [])
        if isinstance(deleted, list):
            for name in deleted:
                if isinstance(name, str) and name in self.PRESETS:
                    self.engines.pop(name, None)
        # custom может и переопределять пресет (своя ссылка у google и т.п.).
        custom = eng_cfg.get("custom", {})
        if isinstance(custom, dict):
            for name, url in custom.items():
                if isinstance(name, str) and isinstance(url, str):
                    self.engines[name] = url
        if not self.engines:
            # Битый конфиг не должен оставить браузер без движка поиска.
            self.engines = dict(self.PRESETS)
        saved_current = eng_cfg.get("current")
        if isinstance(saved_current, str) and saved_current in self.engines:
            self.current = saved_current
        elif "google" in self.engines:
            self.current = "google"
        else:
            self.current = next(iter(self.engines))

    def _write_to_config(self):
        if self.config is None:
            return
        custom = {
            name: url
            for name, url in self.engines.items()
            if name not in self.PRESETS or self.PRESETS[name] != url
        }
        deleted = [name for name in self.PRESETS if name not in self.engines]
        self.config.data["engines"] = {
            "current": self.current,
            "custom": custom,
            "deleted": deleted,
        }

    @contextlib.contextmanager
    def _transaction(self):
        if self.config is None:
            yield
            return
        with self.config.transaction():
            self._load_from_config()
            yield
            self._write_to_config()

    def _reload(self):
        if self.config is None:
            return
        self.config.reload()
        self._load_from_config()

    def _resolve(self, name):
        name = name.lower()
        return self.aliases.get(name, name)

    def set_engine(self, name, term):
        if not name:
            return term.print("Missing argument: <engine>")
        key = self._resolve(name)
        with self._transaction():
            if key not in self.engines:
                return term.print(
                    f"Unknown engine '{name}'. Use /F ENGINE LIST to see available options."
                )
            self.current = key
        term.print(f"Default search engine set to: {key}")

    def add_engine(self, args, term):
        parts = args.split(None, 1)
        if len(parts) < 2 or not parts[0]:
            return term.print(
                "Usage: /F ENGINE ADD <name> <url_template>\n"
                "The URL template must contain {q} where the query goes.\n"
                "Example: /F ENGINE ADD startpage https://www.startpage.com/sp/search?query={q}"
            )
        name, url = parts[0].lower(), parts[1].strip()
        if not _ENGINE_NAME_RE.match(name):
            return term.print(
                "Error: engine name may only contain a-z, digits, '-' and '_'."
            )
        if name in self.aliases:
            return term.print(
                f"Error: '{name}' is a reserved alias for '{self.aliases[name]}'."
            )
        if "{q}" not in url:
            return term.print("Error: URL template must contain a {q} placeholder for the query.")
        with self._transaction():
            self.engines[name] = url
        term.print(f"Added search engine: {name}")

    def remove_engine(self, name, term):
        if not name:
            return term.print("Missing argument: <engine>")
        key = self._resolve(name)
        with self._transaction():
            if key not in self.engines:
                return term.print(f"Unknown engine '{name}'.")
            if key == self.current:
                return term.print("Error: Cannot remove the currently active engine. Switch first.")
            del self.engines[key]
        term.print(f"Removed search engine: {key}")

    def list_engines(self, term):
        self._reload()
        term.print("Search engines:\n")
        for name, url in self.engines.items():
            marker = "●" if name == self.current else " "
            term.print(f"{marker} {name:<12} {url}")

    def build_url(self, query):
        self._reload()
        template = self.engines[self.current]
        return template.replace("{q}", quote(query, safe=""))
