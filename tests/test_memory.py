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

import os

from fryvo.core import memory


def test_format_bytes():
    assert memory.format_bytes(0) == "0 B"
    assert memory.format_bytes(1536) == "1.5 KB"
    assert memory.format_bytes(1536, compact=True) == "1.5K"
    assert memory.format_bytes(5 * 1024**3, compact=True) == "5.0G"
    assert memory.format_bytes(None) == "?"
    assert memory.format_bytes(float("nan")) == "?"
    assert memory.format_bytes(-1) == "?"
    assert memory.format_bytes(True) == "?"


def test_browser_memory_of_current_process():
    data = memory.browser_memory(os.getpid())
    assert data["running"] is True
    assert data["used"] > 0
    assert data["metric"] in ("pss", "rss")
    assert data["process_count"] >= 1


def test_proc_pss_parses_smaps_rollup(monkeypatch):
    monkeypatch.setattr(
        memory,
        "_read_text",
        lambda path: (
            "00400000-00401000 r--p 00000000 00:00 0\n"
            "Pss:               128 kB\n"
            "Pss_Anon:           64 kB\n"
        ),
    )
    assert memory._proc_pss(123) == 128 * 1024

    monkeypatch.setattr(memory, "_read_text", lambda path: None)
    assert memory._proc_pss(123) is None

    monkeypatch.setattr(memory, "_read_text", lambda path: "Pss: nope kB\n")
    assert memory._proc_pss(123) is None


def test_browser_memory_falls_back_to_rss(monkeypatch):
    monkeypatch.setattr(memory, "_proc_pss", lambda pid: None)
    data = memory.browser_memory(os.getpid())
    assert data["used"] > 0
    assert data["metric"] == "rss"


def test_browser_memory_for_missing_process():
    assert memory.browser_memory(-1) == {"running": False}


def test_daemon_pid_checks_cmdline(tmp_path, monkeypatch):
    lock = tmp_path / "daemon.lock"
    lock.write_text(str(os.getpid()), encoding="utf-8")
    monkeypatch.setattr(memory, "daemon_lock_path", lambda: lock)
    monkeypatch.setattr(
        memory,
        "_cmdline",
        lambda pid: "python -m fryvo.browser_manager",
    )
    assert memory.daemon_pid() == os.getpid()

    monkeypatch.setattr(memory, "_cmdline", lambda pid: "bash")
    assert memory.daemon_pid() is None


def test_pressure_style():
    assert memory.pressure_style({}) == "green"
    assert memory.pressure_style(
        {"system_total": 100, "system_available": 50}
    ) == "green"
    assert memory.pressure_style(
        {"system_total": 100, "system_available": 15}
    ) == "yellow"
    assert memory.pressure_style(
        {"system_total": 100, "system_available": 5}
    ) == "red"


def test_memory_monitor_caches_and_indicator(monkeypatch):
    calls = []

    def fake_browser_memory(pid):
        calls.append(pid)
        return {"running": True, "used": 300 * 1024**2, "process_count": 4}

    monkeypatch.setattr(memory, "browser_memory", fake_browser_memory)
    monkeypatch.setattr(
        memory,
        "system_memory",
        lambda: {"system_total": 8 * 1024**3, "system_available": 4 * 1024**3},
    )
    monitor = memory.MemoryMonitor(ttl=60, pid_provider=lambda: 123)

    first = monitor.snapshot()
    second = monitor.snapshot()
    assert first == second
    assert calls == [123]
    assert first["used"] == 300 * 1024**2
    assert monitor.indicator() == ("300.0M", "green")

    monitor.snapshot(force=True)
    assert calls == [123, 123]


def test_proc_stat_cache_reads_only_own_and_new_pids(monkeypatch):
    memory.reset_proc_cache()
    fake_procs = {"100": (7, 1024), "101": (7, 2048), "102": (9, 4096)}
    stat_calls = []
    pss_calls = []

    def fake_proc_stat(pid):
        stat_calls.append(pid)
        return fake_procs.get(str(pid))

    def fake_proc_pss(pid):
        pss_calls.append(pid)
        return pid * 100

    monkeypatch.setattr(memory, "_proc_stat", fake_proc_stat)
    monkeypatch.setattr(memory, "_proc_pss", fake_proc_pss)
    monkeypatch.setattr(
        memory.os, "listdir", lambda path: ["100", "101", "102", "self"]
    )

    first = memory.browser_memory(100)
    assert first == {
        "running": True,
        "used": 20100,
        "metric": "pss",
        "process_count": 2,
    }
    # 100 (own), 101, 102 и повторный 100 внутри цикла.
    assert stat_calls.count(100) >= 1
    assert 101 in stat_calls and 102 in stat_calls
    assert sorted(pss_calls) == [100, 101]

    stat_calls.clear()
    pss_calls.clear()
    second = memory.browser_memory(100)
    assert second == first
    # Второй снимок читает stat только для собственного pid: остальные
    # session/rss взяты из кеша, PSS по-прежнему свежий.
    assert stat_calls == [100]
    assert sorted(pss_calls) == [100, 101]

    # Новый процесс в /proc обнаруживается сразу.
    stat_calls.clear()
    fake_procs["103"] = (7, 4096)
    monkeypatch.setattr(
        memory.os,
        "listdir",
        lambda path: ["100", "101", "102", "103", "self"],
    )
    third = memory.browser_memory(100)
    assert third["process_count"] == 3
    assert 103 in stat_calls
    assert 102 not in stat_calls
    assert 103 in pss_calls
