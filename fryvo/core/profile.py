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

"""Профиль пользователя FRYVO: имя и язык страниц.

Хранится в ~/.config/fryvo/profile.json (или в $XDG_CONFIG_HOME/fryvo),
то есть вне проекта и не попадает в git.
"""
import contextlib
import json
import os
import re
from pathlib import Path

from fryvo.core.lock import FileLock
from fryvo.core.paths import (
    ensure_private_dir,
    harden_fd,
    harden_file,
    profile_path,
)

LANG_NAMES = {
    "ru": "Русский",
    "en": "English",
    "ky": "Кыргызча",
    "kk": "Қазақша",
    "uk": "Українська",
    "de": "Deutsch",
    "fr": "Français",
    "es": "Español",
    "tr": "Türkçe",
}

_LANG_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z]{2,4})?$")


def normalize_lang(code):
    """ru, RU, ru_ru -> ru, ru, ru-RU. Бросает ValueError на мусор."""
    code = code.strip().replace("_", "-")
    if not _LANG_RE.match(code):
        raise ValueError("language code looks like: ru, en, ky, ru-RU")
    parts = code.split("-")
    parts[0] = parts[0].lower()
    if len(parts) == 2:
        region = parts[1]
        parts[1] = region.upper() if len(region) == 2 else region.title()
    return "-".join(parts)


def build_accept_language(code):
    """ru -> 'ru,en;q=0.8'; ru-RU -> 'ru-RU,ru;q=0.9,en;q=0.8'."""
    base = code.split("-")[0]
    parts = [code]
    if code != base:
        parts.append(f"{base};q=0.9")
    if base != "en":
        parts.append("en;q=0.8")
    return ",".join(parts)


class ProfileStore:
    def __init__(self, path=None):
        self.path = Path(path) if path else profile_path()
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self._lock = None
        self._lock_depth = 0
        self._data = {}
        self.load()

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

    def load(self):
        with self._locked():
            try:
                with open(self.path, encoding="utf-8") as f:
                    data = json.load(f)
                self._data = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                self._data = {}

    def _write(self):
        ensure_private_dir(self.path.parent)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        harden_fd(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)
        harden_file(tmp, 0o600)
        os.replace(tmp, self.path)

    def save(self):
        with self._locked():
            self._write()

    @property
    def name(self):
        self.load()
        value = self._data.get("name")
        if isinstance(value, str) and value:
            return value
        return os.environ.get("USER") or "user"

    @property
    def lang(self):
        self.load()
        value = self._data.get("lang")
        return value if isinstance(value, str) and value else None

    def set_name(self, value):
        value = " ".join(value.split())
        if not value:
            raise ValueError("name is empty")
        if len(value) > 32:
            raise ValueError("name is longer than 32 characters")
        with self._locked():
            self.load()
            self._data["name"] = value
            self.save()

    def set_lang(self, value):
        if value.strip().lower() in ("auto", "default", "off"):
            code = None
        else:
            code = normalize_lang(value)
        with self._locked():
            self.load()
            if code is None:
                self._data.pop("lang", None)
            else:
                self._data["lang"] = code
            self.save()

    def accept_language(self):
        """Значение заголовка Accept-Language или None (язык не задан)."""
        return build_accept_language(self.lang) if self.lang else None

    def lang_label(self):
        if not self.lang:
            return "auto (system default)"
        name = LANG_NAMES.get(self.lang.split("-")[0])
        return f"{self.lang} ({name})" if name else self.lang

    def card(self, engine):
        title = "FRYVO · Profile"
        rows = [
            f"Hello, {self.name}!",
            "",
            f"Name      {self.name}",
            f"Language  {self.lang_label()}",
            f"Search    {engine}",
        ]
        width = max(40, len(title) + 4, *(len(r) + 4 for r in rows))
        lines = [
            "╭" + "─" * width + "╮",
            "│" + title.center(width) + "│",
            "├" + "─" * width + "┤",
        ]
        for row in rows:
            lines.append("│" + ("  " + row).ljust(width) + "│")
        lines.append("╰" + "─" * width + "╯")
        return "\n".join(lines)
