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
from pathlib import Path

try:
    import fcntl
except ImportError:  # не Linux - работаем без блокировки
    fcntl = None

from fryvo.core.paths import ensure_private_dir, harden_fd, profile_data_dir


class HistoryManager:
    """
    История переходов по каждому рабочему пространству. Хранится в данных
    профиля пользователя (~/.local/share/fryvo/profiles/default/history.json),
    то есть вне папки проекта и не попадает в git:
    {"<пространство>": ["url1", "url2", ...]}.

    Записывает всё, что реально было открыто: команды /F GO, /F OPEN и
    /F SEARCH из терминала, а также переходы по ссылкам внутри самой
    страницы (демон сообщает о них через record()).
    """

    MAX_PER_SESSION = 500
    DEFAULT_LIST_LIMIT = 20

    def __init__(self, config=None, path=None):
        self.config = config
        self.path = Path(path) if path else profile_data_dir() / "history.json"
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        existed = self.path.exists()
        self.data = self._load()
        if not existed:
            self._migrate_from_config()

    @contextlib.contextmanager
    def _locked(self):
        """Эксклюзивная блокировка history.json для нескольких процессов.

        Историю пишут и CLI (удаление/очистка), и демон (переходы по
        ссылкам внутри страниц), поэтому каждое изменение делает
        read-modify-write под flock, а не по устаревшей копии в памяти.
        """
        if fcntl is None:
            yield
            return
        ensure_private_dir(self.path.parent)
        fd = os.open(self.lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        harden_fd(fd, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    # ---------- хранение ----------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            # Файл повреждён: не затираем его, а откладываем в сторону
            try:
                os.replace(self.path, self.path.with_name(self.path.name + ".bad"))
            except OSError:
                pass
            return {}
        return self._clean(raw)

    @staticmethod
    def _clean(raw):
        if not isinstance(raw, dict):
            return {}
        return {
            str(name): [u for u in urls if isinstance(u, str)]
            for name, urls in raw.items()
            if isinstance(urls, list)
        }

    def _migrate_from_config(self):
        """Старая версия хранила историю в config.json: переносим один раз."""
        if self.config is None:
            return
        with self._locked():
            if self.path.exists():
                # Пока ждали блокировку, другой процесс уже создал файл.
                self.data = self._load()
                return
            # Читаем и чистим config под его транзакцией, чтобы не затереть
            # изменения (sessions и т.п.) другого терминала устаревшей копией.
            with self.config.transaction():
                legacy = self._clean(self.config.data.get("history"))
                if not legacy:
                    return
                self.data = legacy
                # Из конфига убираем только после успешной записи нового файла.
                if not self._write():
                    return
                self.config.data.pop("history", None)

    def _write(self):
        try:
            ensure_private_dir(self.path.parent)
            tmp = self.path.with_name(self.path.name + ".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            harden_fd(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            return True
        except OSError:
            # Не роняем браузер из-за диска: в худшем случае не сохранится
            return False

    def _save(self):
        self._write()

    def record(self, session, url):
        if not session or not url:
            return
        with self._locked():
            self.data = self._load()
            entries = self.data.setdefault(session, [])
            if entries and entries[-1] == url:
                # Не дублируем подряд идущие одинаковые переходы
                # (например, /F RELOAD не должен раздувать историю).
                return
            entries.append(url)
            if len(entries) > self.MAX_PER_SESSION:
                del entries[: len(entries) - self.MAX_PER_SESSION]
            self._save()

    def load_data(self):
        """Свежие данные с диска (для проверок без записи)."""
        with self._locked():
            return self._load()

    def get_url(self, session, index):
        self.data = self._load()
        entries = self.data.get(session, [])
        if index < 1 or index > len(entries):
            return None
        return entries[index - 1]

    def recent_urls(self, session):
        """URL-адреса пространства для автодополнения: свежие сверху."""
        self.data = self._load()
        return list(reversed(self.data.get(session, [])))

    def search(self, session, query, all_workspaces=False):
        """Найти URL с подстрокой query (без учёта регистра).

        Возвращает список (номер_в_истории, workspace, url), свежие сверху.
        Номера совпадают с /F HISTORY LIST и /F HISTORY GO.
        """
        q = (query or "").strip().lower()
        if not q:
            return []
        with self._locked():
            data = self._load()
            self.data = data
        if all_workspaces:
            scopes = list(data.items())
        else:
            scopes = [(session, data.get(session, []))]
        results = []
        for name, entries in scopes:
            for index in range(len(entries), 0, -1):
                url = entries[index - 1]
                if q in url.lower():
                    results.append((index, name, url))
        return results

    def delete_entry(self, session, index, term):
        with self._locked():
            self.data = self._load()
            entries = self.data.get(session, [])
            if index < 1 or index > len(entries):
                return term.print(f"No history entry #{index} for workspace '{session}'.")
            url = entries.pop(index - 1)
            self._save()
        term.print(f"Deleted #{index}: {url}")

    def list_history(self, session, term, args=""):
        self.data = self._load()
        if args.strip().upper() == "ALL":
            return self._list_all_workspaces(term)

        entries = self.data.get(session, [])
        if not entries:
            return term.print(f"No history for workspace '{session}'.")

        limit = min(self.DEFAULT_LIST_LIMIT, len(entries))
        start = len(entries) - limit

        term.print(f"History for workspace '{session}' ({len(entries)} total, most recent last):\n")
        for i in range(start, len(entries)):
            term.print(f"  {i + 1:>3}  {entries[i]}")

        if start > 0:
            term.print(
                f"\n  ...{start} earlier entries hidden. "
                f"Use /F HISTORY LIST ALL to show history of all workspaces."
            )

    def _list_all_workspaces(self, term):
        """Полная история каждого воркспейса (для /F HISTORY LIST ALL)."""
        workspaces = [(name, entries) for name, entries in self.data.items() if entries]
        if not workspaces:
            return term.print("No history.")
        for index, (name, entries) in enumerate(workspaces):
            if index:
                term.print("")
            term.print(
                f"History for workspace '{name}' ({len(entries)} total, most recent last):\n"
            )
            for i, url in enumerate(entries, 1):
                term.print(f"  {i:>3}  {url}")

    def clear(self, session, term):
        with self._locked():
            self.data = self._load()
            if session in self.data:
                self.data[session] = []
                self._save()
        term.print(f"Cleared history for workspace '{session}'.")

    def clear_all(self, term):
        with self._locked():
            self.data = self._load()
            self.data.clear()
            self._save()
        term.print("Cleared history for all workspaces.")
