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
