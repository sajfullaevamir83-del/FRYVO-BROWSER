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

"""Закладки пользователя.

Хранятся в данных профиля (~/.local/share/fryvo/profiles/default/
bookmarks.json) списком [{"url": ..., "title": ...}]. Файл читается
только во время выполнения команды /F BOOKMARK, а демон и QtWebEngine
о закладках вообще не знают: лишних объектов в памяти браузера нет.
"""
import contextlib
import json
import os
from pathlib import Path

try:
    import fcntl
except ImportError:  # не Linux - работаем без блокировки
    fcntl = None

from fryvo.core.paths import ensure_private_dir, harden_fd, profile_data_dir
from fryvo.core.url_detect import looks_like_url, normalize_url


class BookmarkManager:
    MAX_BOOKMARKS = 500

    def __init__(self, path=None):
        self.path = Path(path) if path else profile_data_dir() / "bookmarks.json"
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        # В конструкторе файл намеренно не читается: закладки нужны только
        # при выполнении команды, поэтому память под них не тратится.

    @contextlib.contextmanager
    def _locked(self):
        """Эксклюзивная блокировка bookmarks.json для нескольких терминалов."""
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
            return []
        except (OSError, ValueError):
            # Повреждённый файл не затираем, а откладываем в сторону.
            try:
                os.replace(self.path, self.path.with_name(self.path.name + ".bad"))
            except OSError:
                pass
            return []
        return self._clean(raw)

    @staticmethod
    def _clean(raw):
        if not isinstance(raw, list):
            return []
        result = []
        seen = set()
        for item in raw:
            if not isinstance(item, dict):
                continue
            url = item.get("url")
            if not isinstance(url, str) or not url or url in seen:
                continue
            title = item.get("title", "")
            if not isinstance(title, str):
                title = ""
            seen.add(url)
            result.append({"url": url, "title": title.strip()})
        return result

    def _write(self, entries):
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            ensure_private_dir(self.path.parent)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            harden_fd(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(entries, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            return True
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            # Проблемы с диском не должны ронять браузер.
            return False

    @staticmethod
    def _label(entry):
        title = entry.get("title") or ""
        return f"{title} — {entry['url']}" if title else entry["url"]

    # ---------- операции ----------
    def entries(self):
        """Список закладок с диска (для списка и Tab-дополнения)."""
        with self._locked():
            return self._load()

    def add(self, url, title, term):
        url = (url or "").strip()
        if not url or not looks_like_url(url):
            return term.print(
                "Error: not a valid URL.\n"
                "Usage: /F BOOKMARK ADD <url> [title]"
            )
        url = normalize_url(url)
        title = " ".join((title or "").split())
        with self._locked():
            entries = self._load()
            for index, entry in enumerate(entries, 1):
                if entry["url"] == url:
                    if title and entry["title"] != title:
                        entry["title"] = title
                        if not self._write(entries):
                            return term.print("Error: failed to save bookmarks.")
                        return term.print(
                            f"Updated bookmark #{index}: {self._label(entry)}"
                        )
                    return term.print(
                        f"Bookmark already exists (#{index}): {self._label(entry)}"
                    )
            if len(entries) >= self.MAX_BOOKMARKS:
                return term.print(
                    f"Error: bookmark limit reached ({self.MAX_BOOKMARKS}). "
                    "Delete some first."
                )
            entry = {"url": url, "title": title}
            entries.append(entry)
            if not self._write(entries):
                return term.print("Error: failed to save bookmarks.")
            index = len(entries)
        term.print(f"Added bookmark #{index}: {self._label(entry)}")

    def list(self, term):
        with self._locked():
            entries = self._load()
        if not entries:
            return term.print("No bookmarks.")
        term.print(f"Bookmarks ({len(entries)}):\n")
        for index, entry in enumerate(entries, 1):
            term.print(f"  {index:>3}  {self._label(entry)}")

    def get_url(self, index):
        with self._locked():
            entries = self._load()
        if index < 1 or index > len(entries):
            return None
        return entries[index - 1]["url"]

    def delete(self, index, term):
        with self._locked():
            entries = self._load()
            if index < 1 or index > len(entries):
                return term.print(f"No bookmark #{index}.")
            entry = entries.pop(index - 1)
            if not self._write(entries):
                return term.print("Error: failed to save bookmarks.")
        term.print(f"Deleted bookmark #{index}: {self._label(entry)}")

    def rename(self, index, title, term):
        """Изменить название закладки по её номеру."""
        title = " ".join((title or "").split())
        with self._locked():
            entries = self._load()
            if index < 1 or index > len(entries):
                return term.print(f"No bookmark #{index}.")
            if not title:
                return term.print("Error: title cannot be empty.")
            entry = entries[index - 1]
            if entry["title"] == title:
                return term.print(
                    f"Bookmark #{index} is already titled: {self._label(entry)}"
                )
            entry["title"] = title
            if not self._write(entries):
                return term.print("Error: failed to save bookmarks.")
        term.print(f"Renamed bookmark #{index}: {self._label(entry)}")

    def clear(self, term):
        with self._locked():
            if not self._write([]):
                return term.print("Error: failed to save bookmarks.")
        term.print("Cleared all bookmarks.")

    # ---------- экспорт / импорт ----------
    @staticmethod
    def _prepare_path(path):
        return os.path.expanduser((path or "").strip())

    @staticmethod
    def _validate(raw):
        """Список (url, title) из содержимого файла + число мусорных записей."""
        valid, invalid = [], 0
        for item in raw:
            if not isinstance(item, dict):
                invalid += 1
                continue
            url = item.get("url")
            if not isinstance(url, str) or not looks_like_url(url):
                invalid += 1
                continue
            title = item.get("title", "")
            title = " ".join(title.split()) if isinstance(title, str) else ""
            valid.append((normalize_url(url), title))
        return valid, invalid

    def export(self, path, term):
        """Записать все закладки в JSON-файл (тот же формат, что и импорт)."""
        path = self._prepare_path(path)
        if not path:
            return term.print("Usage: /F BOOKMARK EXPORT [file]")
        with self._locked():
            entries = self._load()
        tmp = path + ".tmp"
        try:
            # Файл содержит личные ссылки: только для владельца и с
            # атомарной заменой, чтобы обрыв записи не портил экспорт.
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            harden_fd(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(entries, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except OSError as e:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return term.print(f"Error: failed to write {path}: {e}")
        term.print(f"Exported {len(entries)} bookmark(s) to {path}")

    def import_file(self, path, term):
        """Прочитать JSON-файл и слить закладки в текущий список."""
        path = self._prepare_path(path)
        if not path:
            return term.print("Usage: /F BOOKMARK IMPORT <file>")
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            return term.print(f"Error: file not found: {path}")
        except OSError as e:
            return term.print(f"Error: failed to read {path}: {e}")
        except ValueError:
            return term.print(f"Error: {path} is not valid JSON.")
        if not isinstance(raw, list):
            return term.print(
                f"Error: {path} is not a bookmarks file (expected a JSON list)."
            )

        valid, invalid = self._validate(raw)
        added = updated = duplicates = over_limit = 0
        seen = set()  # повтор внутри одного файла - дубликат
        with self._locked():
            entries = self._load()
            known = {entry["url"]: index for index, entry in enumerate(entries)}
            for url, title in valid:
                if url in seen:
                    duplicates += 1
                    continue
                seen.add(url)
                index = known.get(url)
                if index is not None:
                    # Повторная закладка: обновляем название, если дали новое.
                    if title and entries[index]["title"] != title:
                        entries[index]["title"] = title
                        updated += 1
                    else:
                        duplicates += 1
                    continue
                if len(entries) >= self.MAX_BOOKMARKS:
                    over_limit += 1
                    continue
                entries.append({"url": url, "title": title})
                known[url] = len(entries) - 1
                added += 1
            if (added or updated) and not self._write(entries):
                return term.print("Error: failed to save bookmarks.")

        parts = [f"{added} added", f"{updated} updated"]
        if duplicates:
            parts.append(f"{duplicates} duplicates")
        if invalid:
            parts.append(f"{invalid} invalid")
        if over_limit:
            parts.append(f"{over_limit} over the {self.MAX_BOOKMARKS} limit")
        term.print("Imported bookmarks: " + ", ".join(parts) + ".")
