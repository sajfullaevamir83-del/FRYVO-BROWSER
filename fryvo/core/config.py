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

import json
import os

from fryvo.core.paths import config_path


class ConfigStore:
    """
    Простое персистентное хранилище настроек Fryvo.
    Читает/пишет один JSON-файл. Ничего не знает о том, что в нём лежит -
    остальные модули (SessionManager, SearchEngineManager, HistoryManager)
    сами читают и пишут свои ключи в self.data.
    """

    DEFAULT_PATH = str(config_path())

    def __init__(self, path=None):
        self.path = path or self.DEFAULT_PATH
        self.data = self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            # Нет файла, нет прав, путь занят файлом, битый JSON -
            # в любом случае стартуем с пустыми настройками.
            return {}
        return data if isinstance(data, dict) else {}

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp_path = self.path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            # Атомарная замена - если что-то оборвётся посреди записи
            # (крэш, отключение питания), старый конфиг не побьётся.
            os.replace(tmp_path, self.path)
        except OSError:
            # Не роняем браузер из-за проблем с диском/правами -
            # в худшем случае просто не сохранится текущее состояние.
            pass
