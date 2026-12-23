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

"""Список скачанных файлов.

Записи создаёт демон при старте скачивания и обновляет по его завершении,
отмене или обрыве; CLI читает файл только для команды /F DOWNLOAD LIST.
Файл лежит рядом с историей (~/.local/share/fryvo/profiles/default/
downloads.json) в формате [{"url": ..., "file": ..., "state": ...,
"ts": ...}] и, как история, защищён flock: демон пишет, CLI читает под
той же блокировкой.
"""
import contextlib
import json
import math
import os
import shutil
import subprocess
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # не Linux - работаем без блокировки
    fcntl = None

from fryvo.core.paths import ensure_private_dir, harden_fd, profile_data_dir


def _fmt_size(size):
    """1536 -> '1.5 KB', 1024 -> '1.0 KB'."""
    if size < 1024:
        return f"{size} B"
    value = float(size)
    for unit in ("KB", "MB", "GB", "TB"):
        value /= 1024
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"


def _short_path(path):
    """Домашняя папка сокращается до ~, остальное показывается целиком."""
    home = os.path.expanduser("~")
    if home and path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def _fmt_time(ts):
    if (
        not isinstance(ts, (int, float))
        or isinstance(ts, bool)
        or not math.isfinite(ts)
        or ts <= 0
    ):
        return "--"
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except (ValueError, OSError, OverflowError):
        return "--"


# Состояния скачивания -> знак в списке.
_MARKS = {
    "completed": "✓",
    "downloading": "…",
    "cancelled": "✗",
    "interrupted": "⚠",
}


class DownloadManager:
    """Список скачанных файлов всех рабочих пространств."""

    MAX_ENTRIES = 500
    DEFAULT_LIST_LIMIT = 20

    def __init__(self, path=None):
        self.path = Path(path) if path else profile_data_dir() / "downloads.json"
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        # В конструкторе файл не читается: он нужен только при записи
        # (демон) и при /F DOWNLOAD LIST (CLI).

    @contextlib.contextmanager
    def _locked(self):
        """Эксклюзивная блокировка downloads.json для демона и CLI."""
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
        for item in raw:
            if not isinstance(item, dict):
                continue
            path = item.get("file")
            if not isinstance(path, str) or not path:
                continue
            url = item.get("url")
            state = item.get("state")
            ts = item.get("ts")
            result.append({
                "url": url if isinstance(url, str) else "",
                "file": path,
                "state": state if isinstance(state, str) else "",
                "ts": ts
                if isinstance(ts, (int, float)) and not isinstance(ts, bool)
                else None,
            })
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

    def entries(self):
        """Список записей с диска (для списка и тестов)."""
        with self._locked():
            return self._load()

    def ordered_entries(self):
        """Все записи, свежие сверху (нумерация как в /fdl)."""
        with self._locked():
            return list(reversed(self._load()))

    def entry_at(self, number):
        """Запись по номеру из /fdl (1 = самая свежая) или None."""
        try:
            index = int(number)
        except (TypeError, ValueError):
            return None
        if index < 1:
            return None
        entries = self.ordered_entries()
        if index > len(entries):
            return None
        return entries[index - 1]

    def latest_active(self):
        """Самое свежее скачивание в состоянии downloading (или None)."""
        for entry in self.ordered_entries():
            if entry.get("state") == "downloading":
                return entry
        return None

    @staticmethod
    def open_file(path, folder=False):
        """Открыть файл или его папку системным обработчиком (без shell)."""
        target = str(path)
        if not target:
            raise OSError("empty path")
        if folder:
            target = os.path.dirname(os.path.abspath(target)) or "."
        if not os.path.exists(target):
            raise FileNotFoundError(target)
        opener = shutil.which("xdg-open") or shutil.which("gio")
        if not opener:
            raise OSError("xdg-open is not installed")
        command = [opener, target] if os.path.basename(opener) == "xdg-open" else [
            opener, "open", target
        ]
        subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return target

    # ---------- операции ----------
    def record(self, url, path):
        """Новое скачивание: демон зовёт при старте, state = downloading."""
        if not path:
            return
        with self._locked():
            entries = self._load()
            entries.append({
                "url": url if isinstance(url, str) else "",
                "file": str(path),
                "state": "downloading",
                "ts": time.time(),
            })
            if len(entries) > self.MAX_ENTRIES:
                del entries[: len(entries) - self.MAX_ENTRIES]
            self._write(entries)

    def update(self, path, state):
        """Обновить состояние самого свежего скачивания этого файла."""
        if not path:
            return
        with self._locked():
            entries = self._load()
            for entry in reversed(entries):
                if entry["file"] == str(path):
                    if entry["state"] == state:
                        return
                    entry["state"] = state
                    self._write(entries)
                    return

    # ---------- список ----------
    @staticmethod
    def _line(entry):
        state = entry.get("state", "")
        mark = _MARKS.get(state, "·")
        when = _fmt_time(entry.get("ts"))
        path = entry.get("file", "")
        short = _short_path(path)
        size = ""
        if path and os.path.exists(path):
            try:
                size = f" ({_fmt_size(os.path.getsize(path))})"
            except OSError:
                size = ""
        elif state == "completed":
            size = " (file missing)"
        line = f"{mark}  {when}  {short}{size}"
        url = entry.get("url", "")
        if url:
            line += f"  {url}"
        return line

    def list(self, term, args=""):
        with self._locked():
            entries = self._load()
        if not entries:
            return term.print("No downloads.")

        show_all = (args or "").strip().upper() == "ALL"
        ordered = list(reversed(entries))  # свежие сверху
        limit = len(ordered) if show_all else min(
            self.DEFAULT_LIST_LIMIT, len(ordered)
        )
        shown, hidden = ordered[:limit], ordered[limit:]

        term.print(f"Downloads ({len(entries)} total, newest first):\n")
        for index, entry in enumerate(shown, 1):
            term.print(f"  {index:>3}  {self._line(entry)}")

        if hidden:
            term.print(
                f"\n  ...{len(hidden)} older entries hidden. "
                "Use /F DOWNLOAD LIST ALL to show all downloads."
            )
