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
