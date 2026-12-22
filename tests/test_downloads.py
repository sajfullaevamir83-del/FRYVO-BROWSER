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

from fryvo.core.downloads import DownloadManager


class FakeTerm:
    def __init__(self):
        self.lines = []

    def print(self, text):
        self.lines.append(text)

    def output(self):
        return "\n".join(self.lines)


def make(tmp_path):
    return DownloadManager(str(tmp_path / "downloads.json")), FakeTerm()


def test_record_and_update_state(tmp_path):
    mgr, _term = make(tmp_path)
    mgr.record("https://example.com/file.zip", str(tmp_path / "file.zip"))
    entries = mgr.entries()
    assert len(entries) == 1
    assert entries[0]["url"] == "https://example.com/file.zip"
    assert entries[0]["file"] == str(tmp_path / "file.zip")
    assert entries[0]["state"] == "downloading"
    assert entries[0]["ts"] > 0

    mgr.update(str(tmp_path / "file.zip"), "completed")
    assert mgr.entries()[0]["state"] == "completed"

    # Неизвестный путь и пустые аргументы ничего не ломают
    mgr.update(str(tmp_path / "other.zip"), "completed")
    mgr.update("", "completed")
    mgr.record("", "")
    assert len(mgr.entries()) == 1


def test_update_touches_newest_matching_entry(tmp_path):
    mgr, _term = make(tmp_path)
    mgr.record("https://a.example", "/tmp/same.zip")
    mgr.record("https://b.example", "/tmp/same.zip")
    mgr.update("/tmp/same.zip", "completed")
    states = [e["state"] for e in mgr.entries()]
    assert states == ["downloading", "completed"]


def test_persists_and_second_instance_sees(tmp_path):
    # как CLI и демон: два экземпляра над одним файлом
    daemon = make(tmp_path)[0]
    cli = make(tmp_path)[0]

    daemon.record("https://a.example", "/tmp/a.zip")
    assert cli.entries()[0]["url"] == "https://a.example"

    cli.update("/tmp/a.zip", "interrupted")
    assert daemon.entries()[0]["state"] == "interrupted"

    path = tmp_path / "downloads.json"
    assert json.loads(path.read_text(encoding="utf-8"))[0]["state"] == (
        "interrupted"
    )
    assert DownloadManager(path=path).entries()[0]["state"] == "interrupted"


def test_list_newest_first_with_limit_and_all(tmp_path):
    mgr, term = make(tmp_path)
    for i in range(25):
        mgr.record(f"https://site{i}.example", f"/tmp/site{i}.zip")

    mgr.list(term)
    out = term.output()
    assert "25 total, newest first" in out
    assert "5 older entries hidden" in out
    assert "site24.zip" in out
    assert "site0.zip" not in out
    # свежая запись - под номером 1
    assert out.index("site24.zip") < out.index("site5.zip")

    term.lines.clear()
    mgr.list(term, "all")
    out = term.output()
    assert "older entries hidden" not in out
    assert "site0.zip" in out
    assert "site24.zip" in out

    term.lines.clear()
    mgr.list(term, "nonsense")
    assert "older entries hidden" in term.output()


def test_list_empty(tmp_path):
    mgr, term = make(tmp_path)
    mgr.list(term)
    assert term.output() == "No downloads."


def test_list_shows_size_and_missing_file(tmp_path):
    path = tmp_path / "real.bin"
    path.write_bytes(b"x" * 2048)
    mgr, term = make(tmp_path)
    mgr.record("https://example.com/real.bin", str(path))
    mgr.update(str(path), "completed")
    mgr.record("https://example.com/gone.bin", str(tmp_path / "gone.bin"))
    mgr.update(str(tmp_path / "gone.bin"), "completed")
    mgr.record("https://example.com/active.bin", str(tmp_path / "active.bin"))

    mgr.list(term)
    out = term.output()
    assert "(2.0 KB)" in out
    assert "(file missing)" in out
    # идущее скачивание без файла размером не помечается
    assert out.count("(file missing)") == 1


def test_list_includes_url_and_marks_states(tmp_path):
    mgr, term = make(tmp_path)
    mgr.record("https://example.com/a.zip", "/tmp/a.zip")
    mgr.update("/tmp/a.zip", "cancelled")
    mgr.record("https://example.com/b.zip", "/tmp/b.zip")
    mgr.update("/tmp/b.zip", "interrupted")

    mgr.list(term)
    out = term.output()
    assert "https://example.com/a.zip" in out
    assert "✗" in out
    assert "⚠" in out


def test_max_entries_trims_oldest(tmp_path):
    mgr, _term = make(tmp_path)
    mgr.MAX_ENTRIES = 3
    for i in range(5):
        mgr.record(f"https://site{i}.example", f"/tmp/site{i}.zip")
    files = [e["file"] for e in mgr.entries()]
    assert files == ["/tmp/site2.zip", "/tmp/site3.zip", "/tmp/site4.zip"]


def test_corrupt_file_is_moved_aside(tmp_path):
    path = tmp_path / "downloads.json"
    path.write_bytes(b"\xff\xfe not json")
    mgr = DownloadManager(path=path)
    assert mgr.entries() == []
    bad = tmp_path / "downloads.json.bad"
    assert bad.exists()
    assert bad.read_bytes() == b"\xff\xfe not json"
    assert not path.exists()


def test_clean_ignores_bad_shapes(tmp_path):
    path = tmp_path / "downloads.json"
    path.write_text(
        json.dumps(
            [
                {"url": "https://a.example", "file": "/tmp/a.zip",
                 "state": "completed", "ts": 1.5},
                {"url": 5, "file": "/tmp/b.zip"},
                {"url": "https://c.example"},          # без file
                {"file": 42},                         # file не строка
                "junk",
                {"file": "/tmp/d.zip", "state": True, "ts": "later"},
            ]
        ),
        encoding="utf-8",
    )
    mgr = DownloadManager(path=path)
    entries = mgr.entries()
    assert [e["file"] for e in entries] == ["/tmp/a.zip", "/tmp/b.zip",
                                            "/tmp/d.zip"]
    assert entries[0]["state"] == "completed"
    assert entries[0]["ts"] == 1.5
    assert entries[1]["url"] == ""
    assert entries[2]["state"] == ""
    assert entries[2]["ts"] is None


def test_list_survives_absurd_timestamps(tmp_path):
    path = tmp_path / "downloads.json"
    path.write_text(
        json.dumps(
            [
                {"url": "https://a.example", "file": "/tmp/a.zip",
                 "state": "completed", "ts": 1e300},
                {"url": "https://b.example", "file": "/tmp/b.zip",
                 "state": "completed", "ts": float("nan")},
            ]
        ),
        encoding="utf-8",
    )
    mgr, term = make(tmp_path)
    mgr.path = path
    mgr.list(term)
    out = term.output()
    assert "a.zip" in out and "b.zip" in out
    assert "1970" not in out


def test_file_permissions(tmp_path):
    sub = tmp_path / "nested"
    mgr = DownloadManager(str(sub / "downloads.json"))
    mgr.record("https://a.example", "/tmp/a.zip")
    assert (os.stat(sub).st_mode & 0o777) == 0o700
    assert (os.stat(sub / "downloads.json").st_mode & 0o777) == 0o600
