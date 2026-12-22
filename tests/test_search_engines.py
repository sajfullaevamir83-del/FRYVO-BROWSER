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

from fryvo.core.config import ConfigStore
from fryvo.core.search_engines import SearchEngineManager


class FakeTerm:
    def __init__(self):
        self.lines = []

    def print(self, text):
        self.lines.append(text)

    def output(self):
        return "\n".join(self.lines)


def test_two_instances_keep_custom_engines(tmp_path):
    path = tmp_path / "config.json"
    first = SearchEngineManager(ConfigStore(str(path)))
    second = SearchEngineManager(ConfigStore(str(path)))

    term = FakeTerm()
    first.add_engine("startpage https://www.startpage.com/sp/search?query={q}", term)
    second.add_engine("searx https://searx.example/search?q={q}", term)

    saved = ConfigStore(str(path)).data["engines"]["custom"]
    assert "startpage" in saved
    assert "searx" in saved

    second.list_engines(FakeTerm())
    assert "startpage" in second.engines
    assert "searx" in second.engines

    first.set_engine("startpage", term)
    second.set_engine("bing", term)
    final = ConfigStore(str(path)).data["engines"]
    assert final["current"] == "bing"
    assert final["custom"]["startpage"] == "https://www.startpage.com/sp/search?query={q}"
    assert final["custom"]["searx"] == "https://searx.example/search?q={q}"


def test_remove_sees_engines_added_by_another_instance(tmp_path):
    path = tmp_path / "config.json"
    first = SearchEngineManager(ConfigStore(str(path)))
    second = SearchEngineManager(ConfigStore(str(path)))

    second.add_engine("searx https://searx.example/search?q={q}", FakeTerm())
    term = FakeTerm()
    first.remove_engine("searx", term)
    assert "Removed search engine: searx" in term.output()
    assert "searx" not in ConfigStore(str(path)).data["engines"]["custom"]

    second.list_engines(FakeTerm())
    assert "searx" not in second.engines


def test_remove_preset_persists(tmp_path):
    path = tmp_path / "config.json"
    first = SearchEngineManager(ConfigStore(str(path)))
    term = FakeTerm()
    first.remove_engine("bing", term)
    assert "Removed search engine: bing" in term.output()

    # после перезагрузки списка и в новом экземпляре bing не возвращается
    first.list_engines(FakeTerm())
    assert "bing" not in first.engines
    second = SearchEngineManager(ConfigStore(str(path)))
    assert "bing" not in second.engines
    assert "deleted" in ConfigStore(str(path)).data["engines"]


def test_override_preset_persists_and_builds_url(tmp_path):
    path = tmp_path / "config.json"
    first = SearchEngineManager(ConfigStore(str(path)))
    term = FakeTerm()
    first.add_engine("google https://search.example/?q={q}", term)
    assert "Added search engine: google" in term.output()

    second = SearchEngineManager(ConfigStore(str(path)))
    second.list_engines(FakeTerm())
    assert second.engines["google"] == "https://search.example/?q={q}"
    assert ConfigStore(str(path)).data["engines"]["deleted"] == []

    # возврат стандартного пресета
    second.add_engine("google " + second.PRESETS["google"], FakeTerm())
    third = SearchEngineManager(ConfigStore(str(path)))
    assert third.engines["google"] == third.PRESETS["google"]


def test_add_engine_rejects_alias_and_bad_name(tmp_path):
    path = tmp_path / "config.json"
    manager = SearchEngineManager(ConfigStore(str(path)))

    for name in ("ddg", "g", "bad.name", "../x", "-x"):
        term = FakeTerm()
        manager.add_engine(f"{name} https://example.test/?q={{q}}", term)
        assert "Error" in term.output(), (name, term.output())
        assert name not in manager.engines

    term = FakeTerm()
    manager.add_engine("startpage https://example.test/?q={q}", term)
    assert "Added search engine: startpage" in term.output()


def test_build_url_encodes_slash(tmp_path):
    manager = SearchEngineManager(ConfigStore(str(tmp_path / "config.json")))
    assert manager.build_url("a/b c") == (
        "https://www.google.com/search?q=a%2Fb%20c"
    )


def test_current_falls_back_when_saved_engine_is_gone(tmp_path):
    path = tmp_path / "config.json"
    config = ConfigStore(str(path))
    config.data["engines"] = {
        "current": "missing",
        "custom": {"startpage": "https://s.example/?q={q}"},
        "deleted": ["google", "duckduckgo", "bing", "yandex"],
    }
    config.save()

    manager = SearchEngineManager(ConfigStore(str(path)))
    assert manager.current == "startpage"
    assert manager.build_url("x") == "https://s.example/?q=x"


def test_corrupted_current_type_does_not_crash(tmp_path):
    path = tmp_path / "config.json"
    config = ConfigStore(str(path))
    config.data["engines"] = {"current": ["not", "a", "string"]}
    config.save()

    manager = SearchEngineManager(ConfigStore(str(path)))
    assert manager.current == "google"
