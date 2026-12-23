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

from fryvo.core.config import ConfigStore
from fryvo.core.history_manager import HistoryManager


class FakeTerm:
    def __init__(self):
        self.lines = []

    def print(self, text):
        self.lines.append(text)

    def output(self):
        return "\n".join(self.lines)


def make_history(tmp_path, **kwargs):
    return HistoryManager(path=tmp_path / "history.json", **kwargs)


def test_record_and_get_url(tmp_path):
    history = make_history(tmp_path)
    history.record("main", "https://a.example")
    history.record("main", "https://b.example")
    assert history.get_url("main", 1) == "https://a.example"
    assert history.get_url("main", 2) == "https://b.example"
    assert history.get_url("main", 0) is None
    assert history.get_url("main", 3) is None
    assert history.get_url("other", 1) is None


def test_record_skips_empty_and_consecutive_duplicates(tmp_path):
    history = make_history(tmp_path)
    history.record("main", "")
    history.record("", "https://a.example")
    history.record("main", "https://a.example")
    history.record("main", "https://a.example")
    history.record("main", "https://b.example")
    history.record("main", "https://a.example")
    assert history.data["main"] == [
        "https://a.example",
        "https://b.example",
        "https://a.example",
    ]


def test_history_persists_to_disk(tmp_path):
    history = make_history(tmp_path)
    history.record("main", "https://a.example")
    path = tmp_path / "history.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "main": ["https://a.example"]
    }
    assert HistoryManager(path=path).data == {"main": ["https://a.example"]}


def test_max_per_session_trims_oldest(tmp_path):
    history = make_history(tmp_path)
    history.MAX_PER_SESSION = 3
    for i in range(5):
        history.record("main", f"https://site{i}.example")
    assert history.data["main"] == [
        "https://site2.example",
        "https://site3.example",
        "https://site4.example",
    ]


def test_delete_entry(tmp_path):
    history = make_history(tmp_path)
    history.record("main", "https://a.example")
    history.record("main", "https://b.example")
    term = FakeTerm()
    history.delete_entry("main", 1, term)
    assert history.data["main"] == ["https://b.example"]
    assert "https://a.example" in term.output()

    term = FakeTerm()
    history.delete_entry("main", 9, term)
    assert "No history entry #9" in term.output()


def test_list_history_limit_and_all(tmp_path):
    history = make_history(tmp_path)
    for i in range(25):
        history.record("main", f"https://site{i}.example")

    term = FakeTerm()
    history.list_history("main", term)
    out = term.output()
    assert "25 total" in out
    assert "5 earlier entries hidden" in out
    assert "site0.example" not in out
    assert "site24.example" in out

    term = FakeTerm()
    history.list_history("main", term, "ALL")
    out = term.output()
    assert "earlier entries hidden" not in out
    assert "site0.example" in out
    assert "site24.example" in out


def test_list_history_all_shows_every_workspace(tmp_path):
    history = make_history(tmp_path)
    history.record("main", "https://a.example")
    history.record("work", "https://b.example")
    history.record("work", "https://c.example")

    term = FakeTerm()
    history.list_history("main", term, "ALL")
    out = term.output()
    assert "workspace 'main'" in out
    assert "workspace 'work'" in out
    assert "a.example" in out
    assert "b.example" in out
    assert "c.example" in out


def test_list_history_all_empty(tmp_path):
    history = make_history(tmp_path)
    term = FakeTerm()
    history.list_history("main", term, "ALL")
    assert "No history" in term.output()


def test_list_empty_history(tmp_path):
    history = make_history(tmp_path)
    term = FakeTerm()
    history.list_history("main", term)
    assert "No history" in term.output()


def test_clear_and_clear_all(tmp_path):
    history = make_history(tmp_path)
    history.record("main", "https://a.example")
    history.record("work", "https://b.example")

    term = FakeTerm()
    history.clear("main", term)
    assert history.data["main"] == []
    assert history.data["work"] == ["https://b.example"]

    history.clear_all(term)
    assert history.data == {}
    assert HistoryManager(path=tmp_path / "history.json").data == {}


def test_corrupted_file_is_moved_aside(tmp_path):
    path = tmp_path / "history.json"
    path.write_bytes(b"\xff\xfe not json")
    history = HistoryManager(path=path)
    assert history.data == {}
    bad = tmp_path / "history.json.bad"
    assert bad.exists()
    assert bad.read_bytes() == b"\xff\xfe not json"
    assert not path.exists()


def test_clean_ignores_bad_shapes(tmp_path):
    path = tmp_path / "history.json"
    path.write_text(
        json.dumps({"main": ["https://a.example", 5], "work": "oops", "n": None}),
        encoding="utf-8",
    )
    history = HistoryManager(path=path)
    assert history.data == {"main": ["https://a.example"]}


def test_second_instance_sees_records_without_restart(tmp_path):
    # как CLI и демон: два экземпляра над одним файлом
    cli = make_history(tmp_path)
    daemon = make_history(tmp_path)

    cli.record("main", "https://a.example")
    assert daemon.get_url("main", 1) == "https://a.example"

    # запись из второго экземпляра не затирает первую
    daemon.record("main", "https://b.example")
    cli.record("main", "https://c.example")
    assert HistoryManager(path=tmp_path / "history.json").data["main"] == [
        "https://a.example",
        "https://b.example",
        "https://c.example",
    ]


def test_clear_sees_external_records(tmp_path):
    cli = make_history(tmp_path)
    daemon = make_history(tmp_path)
    cli.record("main", "https://a.example")
    daemon.record("main", "https://b.example")

    term = FakeTerm()
    cli.clear("main", term)
    assert HistoryManager(path=tmp_path / "history.json").data["main"] == []


def test_migrates_legacy_history_from_config(tmp_path):
    config = ConfigStore(str(tmp_path / "config.json"))
    config.data["history"] = {"main": ["https://old.example"]}
    config.save()

    history = HistoryManager(config=config, path=tmp_path / "history.json")
    assert history.data == {"main": ["https://old.example"]}
    assert "history" not in config.data
    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert "history" not in saved

    # повторная загрузка историю из конфига уже не тянет
    config.data["history"] = {"main": ["https://stale.example"]}
    again = HistoryManager(config=config, path=tmp_path / "history.json")
    assert again.data == {"main": ["https://old.example"]}


def test_migration_does_not_clobber_config_changes_from_another_terminal(tmp_path):
    path = tmp_path / "config.json"
    config = ConfigStore(str(path))
    config.data["history"] = {"main": ["https://old.example"]}
    config.save()

    # Другой терминал успевает записать свой ключ после того, как первый
    # прочитал config.json, но до миграции истории.
    other = ConfigStore(str(path))
    other.data["sessions"] = ["main", "work"]
    other.save()

    history = HistoryManager(config=config, path=tmp_path / "history.json")
    assert history.data == {"main": ["https://old.example"]}

    saved = json.loads(path.read_text(encoding="utf-8"))
    assert "history" not in saved
    assert saved["sessions"] == ["main", "work"]


def test_search_matches_case_insensitively_newest_first(tmp_path):
    history = make_history(tmp_path)
    history.record("main", "https://alpha.example/Start")
    history.record("main", "https://beta.example")
    history.record("main", "https://gamma.example/ALPHA")
    history.record("work", "https://alpha.example/work")

    matches = history.search("main", "alpha")
    assert matches == [
        (3, "main", "https://gamma.example/ALPHA"),
        (1, "main", "https://alpha.example/Start"),
    ]
    assert history.search("main", "missing") == []
    assert history.search("main", "   ") == []
    all_matches = history.search("main", "alpha", all_workspaces=True)
    assert all_matches == [
        (3, "main", "https://gamma.example/ALPHA"),
        (1, "main", "https://alpha.example/Start"),
        (1, "work", "https://alpha.example/work"),
    ]
