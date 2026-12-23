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

"""Мониторинг ОЗУ FRYVO через /proc (Linux).

Индикатор в приглашении показывает суммарную память (PSS) демона и всех
его дочерних процессов (QtWebEngineProcess), а /F RAM и /F STATUS добавляют
подробности и свободную память системы. Данные кешируются на секунду,
чтобы не сканировать /proc на каждой нажатой клавише.
"""
import math
import os
import threading
import time
from pathlib import Path

from fryvo.core.paths import daemon_lock_path

try:
    _PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")
except (AttributeError, OSError, ValueError):
    _PAGE_SIZE = 4096

CACHE_TTL = 1.0
# /proc/<pid>/stat читается не для каждого процесса на каждом снимке:
# сессия и RSS процесса кешируются на PROC_STAT_TTL секунд, а список PID
# берётся из /proc каждый раз, поэтому новые процессы видны сразу.
PROC_STAT_TTL = 5.0
_proc_stat_cache = {}
_proc_stat_lock = threading.Lock()


def reset_proc_cache():
    """Сбросить кеш /proc/<pid>/stat (для тестов и измерений)."""
    with _proc_stat_lock:
        _proc_stat_cache.clear()


def _read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _read_pid(path):
    text = _read_text(path)
    if text is None:
        return None
    try:
        pid = int(text.strip())
    except ValueError:
        return None
    return pid if pid > 0 else None


def _cmdline(pid):
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return ""
    return raw.replace(b"\x00", b" ").decode("utf-8", "replace")


def daemon_pid():
    """PID живого демона FRYVO из daemon.lock или None."""
    pid = _read_pid(daemon_lock_path())
    if pid is None:
        return None
    if "fryvo.browser_manager" not in _cmdline(pid):
        return None
    return pid


def _proc_stat(pid):
    """(session_id, rss_bytes) процесса или None.

    /proc/<pid>/stat: поле 2 (comm) может содержать пробелы и скобки,
    поэтому режем по последней ')'. Дальше поля начинаются с state
    (поле 3): session - индекс 3, rss (в страницах) - индекс 21.
    """
    text = _read_text(f"/proc/{pid}/stat")
    if not text:
        return None
    end = text.rfind(")")
    if end < 0:
        return None
    fields = text[end + 2:].split()
    if len(fields) < 22:
        return None
    try:
        session = int(fields[3])
        rss_pages = int(fields[21])
    except ValueError:
        return None
    return session, max(0, rss_pages) * _PAGE_SIZE


def _proc_pss(pid):
    """PSS процесса из /proc/<pid>/smaps_rollup в байтах или None.

    PSS (proportional set size) делит общие страницы между процессами,
    поэтому сумма PSS не считает одну и ту же библиотеку/память несколько
    раз, в отличие от суммы RSS у демона, renderer'а и zygote-процессов.
    """
    text = _read_text(f"/proc/{pid}/smaps_rollup")
    if not text:
        return None
    for line in text.splitlines():
        if line.startswith("Pss:"):
            parts = line.split()
            if len(parts) < 2:
                return None
            try:
                return max(0, int(parts[1])) * 1024
            except ValueError:
                return None
    return None


def browser_memory(pid=None):
    """Суммарная память демона и процессов его сессии.

    Возвращает {"running": bool, "used": байты, "metric": "pss"|"rss",
    "process_count": N}. Основная метрика - PSS; если smaps_rollup
    недоступен (старое ядро/ограничения /proc), берётся RSS.
    Сессия (setsid) выбрана вместо дерева PPID: QtWebEngine может
    переподвешивать процессы, но сессию они наследуют.
    """
    if pid is None:
        pid = daemon_pid()
    if pid is None:
        return {"running": False}
    own = _proc_stat(pid)
    if own is None:
        return {"running": False}

    session_id = own[0]
    total, count, pss_count = 0, 0, 0
    try:
        entries = os.listdir("/proc")
    except OSError:
        entries = []
    now = time.monotonic()
    with _proc_stat_lock:
        previous = _proc_stat_cache
        current = {}
        for entry in entries:
            if not entry.isdigit():
                continue
            child_pid = int(entry)
            cached = previous.get(child_pid)
            info = None
            fresh = False
            if cached is not None and now - cached[2] < PROC_STAT_TTL:
                info = (cached[0], cached[1])
            else:
                info = _proc_stat(child_pid)
                fresh = True
            if info is None:
                continue
            current[child_pid] = (
                info[0],
                info[1],
                now if fresh else cached[2],
            )
            if info[0] != session_id:
                continue
            pss = _proc_pss(child_pid)
            if pss is None:
                rss_info = info if fresh else _proc_stat(child_pid)
                rss = rss_info[1] if rss_info is not None else info[1]
                total += rss
            else:
                total += pss
                pss_count += 1
            count += 1
        _proc_stat_cache.clear()
        _proc_stat_cache.update(current)

    if count == 0:
        pss = _proc_pss(pid)
        total, count = (pss, 1) if pss is not None else (own[1], 1)
        pss_count = 1 if pss is not None else 0
    metric = "pss" if pss_count else "rss"
    return {
        "running": True,
        "used": total,
        "metric": metric,
        "process_count": count,
    }


def system_memory():
    """MemTotal/MemAvailable из /proc/meminfo в байтах."""
    text = _read_text("/proc/meminfo")
    if not text:
        return {}
    values = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if not parts:
            continue
        try:
            values[key] = int(parts[0]) * 1024
        except ValueError:
            continue
    total = values.get("MemTotal")
    available = values.get("MemAvailable", values.get("MemFree"))
    result = {}
    if isinstance(total, int) and total > 0:
        result["system_total"] = total
    if isinstance(available, int) and available >= 0:
        result["system_available"] = available
    return result


def format_bytes(value, compact=False):
    """1536 -> '1.5 KB' или '1.5K'; некорректное значение -> '?'."""
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value < 0
    ):
        return "?"
    units = ("B", "KB", "MB", "GB", "TB")
    size = float(value)
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    if index == 0:
        return f"{int(size)} B" if not compact else f"{int(size)}B"
    if compact:
        return f"{size:.1f}{units[index][0]}"
    return f"{size:.1f} {units[index]}"


def pressure_style(data):
    """Цвет индикатора по запасу памяти системы: green/yellow/red."""
    total = data.get("system_total")
    available = data.get("system_available")
    if not isinstance(total, int) or not isinstance(available, int) or total <= 0:
        return "green"
    ratio = available / total
    if ratio < 0.10:
        return "red"
    if ratio < 0.20:
        return "yellow"
    return "green"


class MemoryMonitor:
    """Кеширующий снимок памяти FRYVO и системы."""

    def __init__(self, ttl=CACHE_TTL, pid_provider=None):
        self.ttl = ttl
        self._pid_provider = pid_provider or daemon_pid
        self._at = 0.0
        self._data = {}

    def snapshot(self, force=False):
        now = time.monotonic()
        if force or not self._data or now - self._at >= self.ttl:
            pid = self._pid_provider()
            data = browser_memory(pid) if pid else {"running": False}
            data.update(system_memory())
            self._data = data
            self._at = now
        return dict(self._data)

    def indicator(self):
        """(текст для приглашения, стиль) или None, если демон не найден."""
        data = self.snapshot()
        if not data.get("running"):
            return None
        return format_bytes(data.get("used"), compact=True), pressure_style(data)
