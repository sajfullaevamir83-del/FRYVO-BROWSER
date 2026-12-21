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
import stat

import pytest

from fryvo.core.profile import (
    ProfileStore,
    build_accept_language,
    normalize_lang,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("ru", "ru"),
        ("RU", "ru"),
        ("ru_ru", "ru-RU"),
        ("RU-ru", "ru-RU"),
        ("ky", "ky"),
        ("zh-hans", "zh-Hans"),
        ("  en  ", "en"),
        ("en-US", "en-US"),
    ],
)
def test_normalize_lang(raw, expected):
    assert normalize_lang(raw) == expected


@pytest.mark.parametrize("bad", ["", "r", "русский", "ru123", "ru-", "-ru", "a" * 10])
def test_normalize_lang_rejects_garbage(bad):
    with pytest.raises(ValueError):
        normalize_lang(bad)


def test_build_accept_language():
    assert build_accept_language("ru") == "ru,en;q=0.8"
    assert build_accept_language("ru-RU") == "ru-RU,ru;q=0.9,en;q=0.8"
    assert build_accept_language("en") == "en"
    assert build_accept_language("en-US") == "en-US,en;q=0.9"


def test_profile_store_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv("USER", "tester")
    store = ProfileStore(tmp_path / "profile.json")
    assert store.name == "tester"
    assert store.lang is None
    assert store.accept_language() is None
    assert store.lang_label() == "auto (system default)"


def test_profile_store_set_name_and_persist(tmp_path):
    path = tmp_path / "nested" / "profile.json"
    store = ProfileStore(path)
    store.set_name("  Фред   Test  ")
    assert store.name == "Фред Test"
    assert json.loads(path.read_text(encoding="utf-8"))["name"] == "Фред Test"

    assert ProfileStore(path).name == "Фред Test"


def test_profile_store_name_validation(tmp_path):
    store = ProfileStore(tmp_path / "profile.json")
    with pytest.raises(ValueError):
        store.set_name("   ")
    with pytest.raises(ValueError):
        store.set_name("x" * 33)


def test_profile_store_lang_and_auto(tmp_path):
    store = ProfileStore(tmp_path / "profile.json")
    store.set_lang("RU_ru")
    assert store.lang == "ru-RU"
    assert store.accept_language() == "ru-RU,ru;q=0.9,en;q=0.8"
    assert "ru-RU" in store.lang_label()

    for auto in ("auto", "default", "off", "AUTO"):
        store.set_lang(auto)
        assert store.lang is None
        assert store.accept_language() is None


def test_profile_store_corrupted_file(tmp_path):
    path = tmp_path / "profile.json"
    path.write_text("not json", encoding="utf-8")
    store = ProfileStore(path)
    assert store.lang is None


def test_profile_file_is_private(tmp_path):
    path = tmp_path / "profile.json"
    store = ProfileStore(path)
    store.set_name("Fred")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_profile_card_contains_fields(tmp_path):
    store = ProfileStore(tmp_path / "profile.json")
    store.set_name("Fred")
    store.set_lang("en")
    card = store.card("duckduckgo")
    assert "Fred" in card
    assert "duckduckgo" in card
    assert "Language" in card
    assert card.splitlines()[0].startswith("╭")
    assert card.splitlines()[-1].startswith("╰")


def test_two_profile_instances_preserve_both_fields(tmp_path):
    path = tmp_path / "profile.json"
    first = ProfileStore(path)
    second = ProfileStore(path)

    first.set_name("Alice")
    assert second.name == "Alice"
    second.set_lang("ru")
    final = ProfileStore(path)
    assert final.name == "Alice"
    assert final.lang == "ru"

    first.set_lang("auto")
    assert ProfileStore(path).name == "Alice"
    assert ProfileStore(path).lang is None
