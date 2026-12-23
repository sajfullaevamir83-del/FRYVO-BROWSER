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

from fryvo.core.bookmarks import BookmarkManager


class FakeTerm:
    def __init__(self):
        self.lines = []

    def print(self, text):
        self.lines.append(text)

    def output(self):
        return "\n".join(self.lines)


def make(tmp_path):
    return BookmarkManager(str(tmp_path / "bookmarks.json")), FakeTerm()


def test_add_list_go_delete_clear(tmp_path):
    mgr, term = make(tmp_path)
    mgr.add("example.com", "Example Site", term)
    assert "Added bookmark #1: Example Site — http://example.com" in term.output()
    assert (tmp_path / "bookmarks.json").exists()

    mgr.add("https://ya.ru", "", term)
    assert "Added bookmark #2: https://ya.ru" in term.output()

    term.lines.clear()
    mgr.list(term)
    out = term.output()
    assert "Bookmarks (2):" in out
    assert "    1  Example Site — http://example.com" in out
    assert "    2  https://ya.ru" in out

    assert mgr.get_url(1) == "http://example.com"
    assert mgr.get_url(2) == "https://ya.ru"
    assert mgr.get_url(0) is None
    assert mgr.get_url(3) is None

    mgr.delete(1, term)
    assert "Deleted bookmark #1: Example Site — http://example.com" in term.output()
    assert [e["url"] for e in mgr.entries()] == ["https://ya.ru"]

    mgr.delete(5, term)
    assert "No bookmark #5." in term.output()

    mgr.clear(term)
    assert "Cleared all bookmarks." in term.output()
    assert mgr.entries() == []
    assert json.loads((tmp_path / "bookmarks.json").read_text()) == []


def test_duplicate_updates_title_and_does_not_grow(tmp_path):
    mgr, term = make(tmp_path)
    mgr.add("example.com", "Old", term)
    mgr.add("http://example.com", "New", term)
    assert "Updated bookmark #1: New — http://example.com" in term.output()
    assert len(mgr.entries()) == 1

    mgr.add("example.com", "", term)
    assert "Bookmark already exists (#1): New — http://example.com" in term.output()
    assert len(mgr.entries()) == 1


def test_invalid_url_rejected(tmp_path):
    mgr, term = make(tmp_path)
    mgr.add("not a url", "", term)
    assert "Error: not a valid URL." in term.output()
    mgr.add("", "title", term)
    assert "Error: not a valid URL." in term.output()
    assert mgr.entries() == []
    assert not (tmp_path / "bookmarks.json").exists()


def test_lazy_load_and_corrupt_file(tmp_path):
    path = tmp_path / "bookmarks.json"
    path.write_text("{broken", encoding="utf-8")
    mgr = BookmarkManager(str(path))
    # Конструктор не читает файл - повреждённый файл ещё на месте.
    assert path.exists()
    assert mgr.entries() == []
    assert not path.exists()
    assert (tmp_path / "bookmarks.json.bad").read_text() == "{broken"

    # Мусорные элементы в валидном JSON отфильтровываются.
    path.write_text(
        json.dumps(
            [
                {"url": "https://ok.example", "title": " OK "},
                {"url": "https://ok.example", "title": "dup"},
                {"url": 123},
                {"title": "no url"},
                "string",
            ]
        ),
        encoding="utf-8",
    )
    assert mgr.entries() == [{"url": "https://ok.example", "title": "OK"}]


def test_bad_json_shapes_are_cleaned(tmp_path):
    path = tmp_path / "bookmarks.json"
    path.write_text('{"url": "https://a.example"}', encoding="utf-8")
    mgr = BookmarkManager(str(path))
    assert mgr.entries() == []


def test_file_permissions(tmp_path):
    sub = tmp_path / "nested"
    mgr = BookmarkManager(str(sub / "bookmarks.json"))
    term = FakeTerm()
    mgr.add("example.com", "", term)
    assert (os.stat(sub).st_mode & 0o777) == 0o700
    assert (os.stat(sub / "bookmarks.json").st_mode & 0o777) == 0o600


def test_two_managers_do_not_lose_updates(tmp_path):
    path = str(tmp_path / "bookmarks.json")
    m1, term = BookmarkManager(path), FakeTerm()
    m2 = BookmarkManager(path)
    m1.add("a.example", "", term)
    m2.add("b.example", "", term)
    assert [e["url"] for e in m1.entries()] == [
        "http://a.example",
        "http://b.example",
    ]


def test_bookmark_limit(tmp_path, monkeypatch):
    mgr, term = make(tmp_path)
    monkeypatch.setattr(mgr, "MAX_BOOKMARKS", 1)
    mgr.add("a.example", "", term)
    mgr.add("b.example", "", term)
    assert "Error: bookmark limit reached (1)." in term.output()
    assert len(mgr.entries()) == 1


def test_export_writes_native_json(tmp_path):
    mgr, term = make(tmp_path)
    mgr.add("example.com", "Example", term)
    mgr.add("https://ya.ru", "", term)

    out = tmp_path / "out.json"
    mgr.export(str(out), term)
    assert "Exported 2 bookmark(s) to" in term.output()
    assert json.loads(out.read_text(encoding="utf-8")) == [
        {"url": "http://example.com", "title": "Example"},
        {"url": "https://ya.ru", "title": ""},
    ]
    assert (os.stat(out).st_mode & 0o777) == 0o600
    assert not (tmp_path / "out.json.tmp").exists()


def test_export_empty_list_still_writes_file(tmp_path):
    mgr, term = make(tmp_path)
    out = tmp_path / "empty.json"
    mgr.export(str(out), term)
    assert "Exported 0 bookmark(s) to" in term.output()
    assert json.loads(out.read_text(encoding="utf-8")) == []


def test_export_to_missing_directory_reports_error(tmp_path):
    mgr, term = make(tmp_path)
    mgr.export(str(tmp_path / "nodir" / "marks.json"), term)
    assert "Error: failed to write" in term.output()
    assert not (tmp_path / "nodir").exists()


def test_export_expands_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    mgr, term = make(tmp_path)
    mgr.add("example.com", "", term)
    mgr.export("~/marks.json", term)
    assert (tmp_path / "marks.json").exists()
    assert "Exported 1 bookmark(s) to" in term.output()


def test_import_roundtrip_into_empty_store(tmp_path):
    src, term = make(tmp_path)
    src.add("example.com", "Example", term)
    export_path = tmp_path / "marks.json"
    src.export(str(export_path), term)

    dst_path = tmp_path / "other" / "bookmarks.json"
    dst = BookmarkManager(str(dst_path))
    term2 = FakeTerm()
    dst.import_file(str(export_path), term2)
    assert "1 added, 0 updated" in term2.output()
    assert dst.entries() == [{"url": "http://example.com", "title": "Example"}]


def test_import_merges_updates_and_counts(tmp_path):
    src = tmp_path / "in.json"
    src.write_text(
        json.dumps(
            [
                {"url": "https://a.example", "title": "A2"},
                {"url": "https://b.example", "title": "B"},
                {"url": "https://a.example", "title": "dup"},
                {"url": "not a url"},
                "junk",
                {"title": "no url"},
            ]
        ),
        encoding="utf-8",
    )
    mgr, term = make(tmp_path)
    mgr.add("https://a.example", "A", term)

    mgr.import_file(str(src), term)
    out = term.output()
    assert "1 added, 1 updated, 1 duplicates, 3 invalid" in out
    assert mgr.entries() == [
        {"url": "https://a.example", "title": "A2"},
        {"url": "https://b.example", "title": "B"},
    ]


def test_import_does_not_touch_store_when_nothing_valid(tmp_path):
    src = tmp_path / "in.json"
    src.write_text(json.dumps(["junk", 42]), encoding="utf-8")
    mgr, term = make(tmp_path)
    mgr.add("keep.example", "", term)

    mgr.import_file(str(src), term)
    assert "0 added, 0 updated, 2 invalid" in term.output()
    assert [e["url"] for e in mgr.entries()] == ["http://keep.example"]


def test_import_respects_bookmark_limit(tmp_path, monkeypatch):
    src = tmp_path / "in.json"
    src.write_text(
        json.dumps(
            [{"url": f"https://site{i}.example"} for i in range(3)]
        ),
        encoding="utf-8",
    )
    mgr, term = make(tmp_path)
    monkeypatch.setattr(mgr, "MAX_BOOKMARKS", 2)
    mgr.import_file(str(src), term)
    out = term.output()
    assert "2 added" in out
    assert "1 over the 2 limit" in out
    assert len(mgr.entries()) == 2


def test_import_error_paths(tmp_path):
    mgr, term = make(tmp_path)

    mgr.import_file(str(tmp_path / "missing.json"), term)
    assert "Error: file not found:" in term.output()

    bad = tmp_path / "bad.json"
    bad.write_text("{broken", encoding="utf-8")
    term.lines.clear()
    mgr.import_file(str(bad), term)
    assert "is not valid JSON" in term.output()

    shaped = tmp_path / "shaped.json"
    shaped.write_text('{"url": "https://a.example"}', encoding="utf-8")
    term.lines.clear()
    mgr.import_file(str(shaped), term)
    assert "expected a JSON list" in term.output()

    term.lines.clear()
    mgr.import_file("", term)
    assert "Usage: /F BOOKMARK IMPORT <file>" in term.output()

    term.lines.clear()
    mgr.export("", term)
    assert "Usage: /F BOOKMARK EXPORT [file]" in term.output()
    assert mgr.entries() == []


def test_rename_bookmark_and_errors(tmp_path):
    mgr, term = make(tmp_path)
    mgr.add("example.com", "Old", term)
    mgr.add("https://ya.ru", "", term)
    term.lines.clear()

    mgr.rename(2, "  Yandex   Search ", term)
    assert "Renamed bookmark #2: Yandex Search — https://ya.ru" in term.output()
    assert mgr.entries()[1]["title"] == "Yandex Search"

    term.lines.clear()
    mgr.rename(2, "Yandex Search", term)
    assert "already titled" in term.output()
    mgr.rename(9, "Nope", term)
    assert "No bookmark #9." in term.output()
    mgr.rename(1, "   ", term)
    assert "Error: title cannot be empty." in term.output()
    assert mgr.entries()[0]["title"] == "Old"
