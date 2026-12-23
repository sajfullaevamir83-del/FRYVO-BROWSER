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
import json
import os

from fryvo.core.lock import FileLock
from fryvo.core.paths import config_path, ensure_private_dir, harden_fd


class ConfigStore:
    """
    Простое персистентное хранилище настроек Fryvo.
    Читает/пишет один JSON-файл. Ничего не знает о том, что в нём лежит -
    остальные модули (SessionManager, SearchEngineManager, HistoryManager)
    сами читают и пишут свои ключи в self.data.

    Несколько терминалов (процессов) могут работать с одним config.json:
    transaction() берёт эксклюзивный flock, перечитывает файл, отдаёт
    self.data на изменение и записывает результат обратно.
    """

    DEFAULT_PATH = str(config_path())

    def __init__(self, path=None):
        self.path = str(path or self.DEFAULT_PATH)
        self.lock_path = self.path + ".lock"
        self._lock = None
        self._lock_depth = 0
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

    @contextlib.contextmanager
    def _locked(self):
        if self._lock_depth:
            self._lock_depth += 1
            try:
                yield
            finally:
                self._lock_depth -= 1
            return
        lock = FileLock(self.lock_path)
        try:
            lock.acquire()
        except OSError:
            # Путь/права недоступны - работаем без блокировки;
            # save() в этом случае так же молча ничего не запишет.
            yield
            return
        self._lock = lock
        self._lock_depth = 1
        try:
            yield
        finally:
            self._lock_depth = 0
            self._lock = None
            lock.release()

    def reload(self):
        """Перечитать файл с диска (под блокировкой)."""
        with self._locked():
            self.data = self._load()
        return self.data

    @contextlib.contextmanager
    def transaction(self):
        """Атомарное чтение-изменение-запись под межпроцессной блокировкой."""
        with self._locked():
            self.data = self._load()
            yield self
            self._write()

    def _write(self):
        tmp_path = self.path + ".tmp"
        try:
            ensure_private_dir(os.path.dirname(self.path) or ".")
            # Настройки пользователя (имена пространств, движки) - 0600.
            fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            harden_fd(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            # Атомарная замена - если что-то оборвётся посреди записи
            # (крэш, отключение питания), старый конфиг не побьётся.
            os.replace(tmp_path, self.path)
        except OSError:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            # Не роняем браузер из-за проблем с диском/правами -
            # в худшем случае просто не сохранится текущее состояние.
            pass

    def save(self):
        with self._locked():
            self._write()
