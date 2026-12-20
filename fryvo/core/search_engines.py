# FRYVO Browser Terminal Edition
# Copyright (C) 2026 FORGENYX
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

from urllib.parse import quote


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

        if config is not None:
            eng_cfg = config.data.get("engines", {})
            custom = eng_cfg.get("custom", {})
            if isinstance(custom, dict):
                self.engines.update(custom)
            saved_current = eng_cfg.get("current")
            if saved_current in self.engines:
                self.current = saved_current

        self._save()

    def _save(self):
        if self.config is None:
            return
        custom = {name: url for name, url in self.engines.items() if name not in self.PRESETS}
        self.config.data["engines"] = {"current": self.current, "custom": custom}
        self.config.save()

    def _resolve(self, name):
        name = name.lower()
        return self.aliases.get(name, name)

    def set_engine(self, name, term):
        if not name:
            return term.print("Missing argument: <engine>")
        key = self._resolve(name)
        if key not in self.engines:
            return term.print(
                f"Unknown engine '{name}'. Use /F ENGINE LIST to see available options."
            )
        self.current = key
        self._save()
        term.print(f"Default search engine set to: {key}")

    def add_engine(self, args, term):
        parts = args.split(" ", 1)
        if len(parts) < 2 or not parts[0]:
            return term.print(
                "Usage: /F ENGINE ADD <name> <url_template>\n"
                "The URL template must contain {q} where the query goes.\n"
                "Example: /F ENGINE ADD startpage https://www.startpage.com/sp/search?query={q}"
            )
        name, url = parts[0].lower(), parts[1].strip()
        if "{q}" not in url:
            return term.print("Error: URL template must contain a {q} placeholder for the query.")
        self.engines[name] = url
        self._save()
        term.print(f"Added search engine: {name}")

    def remove_engine(self, name, term):
        if not name:
            return term.print("Missing argument: <engine>")
        key = self._resolve(name)
        if key not in self.engines:
            return term.print(f"Unknown engine '{name}'.")
        if key == self.current:
            return term.print("Error: Cannot remove the currently active engine. Switch first.")
        del self.engines[key]
        self._save()
        term.print(f"Removed search engine: {key}")

    def list_engines(self, term):
        term.print("Search engines:\n")
        for name, url in self.engines.items():
            marker = "●" if name == self.current else " "
            term.print(f"{marker} {name:<12} {url}")

    def build_url(self, query):
        template = self.engines[self.current]
        return template.replace("{q}", quote(query))
