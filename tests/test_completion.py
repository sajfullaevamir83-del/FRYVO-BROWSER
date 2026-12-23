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

import pytest

from fryvo.core.completion import complete, word_start


CTX = {
    "workspaces": ["main", "study", "work-2", "secret"],
    "private": {"secret"},
    "engines": ["google", "duckduckgo", "bing", "yandex", "startpage"],
    "aliases": {
        "ddg": "duckduckgo",
        "g": "google",
        "b": "bing",
        "y": "yandex",
    },
    "history": [
        "https://new.example/page",
        "https://old.example/page",
        "https://example.com/start",
    ],
}


def texts(pairs):
    return [text for text, _meta in pairs]


def meta_of(pairs, text):
    for item, meta in pairs:
        if item == text:
            return meta
    raise AssertionError(f"no completion {text!r} in {pairs!r}")


def test_empty_input_and_unknown_words():
    assert complete("", 0, CTX) == []
    assert complete("   ", 3, CTX) == []
    assert complete("hello", 5, CTX) == []
    assert complete("/fqqq", 5, CTX) == []
    assert complete("/f zzz", 6, CTX) == []
    assert complete("/fw use zzz", 11, CTX) == []
    assert complete("/fe set zzz", 11, CTX) == []
    assert complete("/fg zzz", 7, CTX) == []


def test_ctx_optional():
    assert complete("", 0) == []
    assert ("/fg", "go") in complete("/f", 2)
    assert complete("/fw use ", 8, None) == []


def test_command_letters_after_prefix():
    result = complete("/f", 2, CTX)
    items = texts(result)
    assert "/fg" in items
    assert "/fb" in items
    assert "/fe" in items
    assert "/fw" in items
    assert "/fy" in items
    assert meta_of(result, "/fg") == "go"
    assert meta_of(result, "/fb") == "back"
    assert meta_of(result, "/fe") == "engine"
    # группы с подкомандами: /fes = engine set
    assert "/fes" in items
    assert meta_of(result, "/fes") == "engine set"
    assert "/fwu" in items
    assert meta_of(result, "/fwu") == "workspace use"
    # полные слова
    assert "/fhelp" in items
    assert meta_of(result, "/fhelp") == "help"


def test_bookmark_commands_and_arguments():
    ctx = dict(CTX)
    ctx["bookmarks"] = [
        {"url": "https://example.com/a", "title": "Alpha"},
        {"url": "https://example.com/b", "title": ""},
    ]
    items = texts(complete("/fk", 3, ctx))
    assert "/fk" in items
    assert "/fkl" in items
    assert meta_of(complete("/fk", 3, ctx), "/fkl") == "bookmark list"
    assert "/fka" in items
    assert "/fkg" in items
    assert "/fkd" in items
    assert "/fkc" in items
    # экспорт/импорт закладок
    assert "/fkx" in items
    assert meta_of(complete("/fk", 3, ctx), "/fkx") == "bookmark export"
    assert "/fki" in items
    assert meta_of(complete("/fk", 3, ctx), "/fki") == "bookmark import"
    assert "/fkr" in items
    assert meta_of(complete("/fk", 3, ctx), "/fkr") == "bookmark rename"
    assert texts(complete("/f book", 7, ctx)) == ["bookmark"]

    go = complete("/fkg ", 5, ctx)
    assert texts(go) == ["1", "2"]
    assert meta_of(go, "1") == "Alpha — https://example.com/a"
    assert meta_of(go, "2") == "https://example.com/b"
    assert texts(complete("/f bookmark del 2", 17, ctx)) == ["2"]
    assert texts(complete("/fkg 1", 6, ctx)) == ["1"]
    assert complete("/fkg x", 6, ctx) == []
    assert texts(complete("/fkr ", 5, ctx)) == ["1", "2"]
    assert texts(complete("/fy", 3, ctx)) and "/fyf" in texts(complete("/fy", 3, ctx))
    assert complete("/fk list ", 9, ctx) == []


def test_download_commands_completion():
    # группа download: /fd, /fdl и полное слово
    items = texts(complete("/f", 2, CTX))
    assert "/fd" in items
    assert meta_of(complete("/f", 2, CTX), "/fd") == "download"
    assert "/fdl" in items
    assert meta_of(complete("/f", 2, CTX), "/fdl") == "download list"
    assert "/fdownload" in items
    assert texts(complete("/f down", 7, CTX)) == ["download"]

    subs = complete("/fd", 3, CTX)
    # полное слово download тоже подхватывается по префиксу
    assert texts(subs) == [
        "/fd", "/fdl", "/fdc", "/fdo", "/fdr", "/fdownload"
    ]
    assert meta_of(subs, "/fdl") == "download list"
    assert meta_of(subs, "/fdc") == "download cancel"
    assert meta_of(subs, "/fdo") == "download open"
    assert meta_of(subs, "/fdr") == "download retry"

    # аргумент list - опциональный all
    assert texts(complete("/fdl ", 5, CTX)) == ["all"]
    line = "/fdl all "
    assert complete(line, len(line), CTX) == []


def test_command_prefix_filters_and_is_case_insensitive():
    fe_items = texts(complete("/fe", 3, CTX))
    assert set(fe_items) == {
        "/fe",
        "/fel",
        "/fes",
        "/fea",
        "/fed",
        "/fengine",
        "/fexit",
    }
    assert "/fg" not in fe_items
    assert texts(complete("/fes", 4, CTX)) == ["/fes"]
    assert texts(complete("/fhe", 4, CTX)) == ["/fhelp"]
    assert texts(complete("/F", 2, CTX))[0] == "/fg"


def test_find_zoom_hardreload_short_completion():
    items = texts(complete("/f", 2, CTX))
    for short, meta in (("/fn", "find"), ("/fz", "zoom"), ("/fu", "hardreload")):
        assert short in items
        assert meta_of(complete(short, len(short), CTX), short) == meta
    assert "/ffind" in items
    assert "/fzoom" in items

    zoom = complete("/fz ", 4, CTX)
    assert texts(zoom) == ["in", "out", "reset"]
    assert meta_of(zoom, "in") == "zoom in (x1.1)"
    assert meta_of(zoom, "out") == "zoom out (/1.1)"
    assert meta_of(zoom, "reset") == "reset zoom to 100%"
    assert texts(complete("/fz o", 5, CTX)) == ["out"]
    assert texts(complete("/f zoom r", 10, CTX)) == ["reset"]
    assert complete("/fz 150", 7, CTX) == []

    find = complete("/fn ", 4, CTX)
    assert texts(find) == ["next", "prev", "clear"]
    assert meta_of(find, "next") == "next match"
    assert meta_of(find, "prev") == "previous match"
    assert meta_of(find, "clear") == "clear highlighting"
    assert texts(complete("/fn n", 5, CTX)) == ["next"]
    assert texts(complete("/f find p", 10, CTX)) == ["prev"]


def test_stop_and_reload_hard_completion():
    assert "/ft" in texts(complete("/f", 2, CTX))
    assert meta_of(complete("/ft", 3, CTX), "/ft") == "stop"
    assert "/fstop" in texts(complete("/f", 2, CTX))
    assert "/fhardreload" in texts(complete("/f", 2, CTX))
    hard = complete("/f reload ", 11, CTX)
    assert texts(hard) == ["hard"]
    assert meta_of(hard, "hard") == "bypass cache"
    assert texts(complete("/f reload h", 12, CTX)) == ["hard"]
    assert texts(complete("/F RELOAD ", 11, CTX)) == ["hard"]
    assert texts(complete("/f reload x", 12, CTX)) == []


def test_mute_completion():
    items = texts(complete("/f", 2, CTX))
    assert "/fm" in items
    assert meta_of(complete("/fm", 3, CTX), "/fm") == "mute"
    assert "/fmute" in items
    assert texts(complete("/fm ", 4, CTX)) == ["on", "off", "toggle"]
    assert meta_of(complete("/fm ", 4, CTX), "on") == "mute audio"
    assert meta_of(complete("/fm ", 4, CTX), "off") == "unmute audio"
    assert meta_of(complete("/fm ", 4, CTX), "toggle") == "toggle audio"
    assert texts(complete("/fm o", 5, CTX)) == ["on", "off"]
    assert texts(complete("/fm of", 6, CTX)) == ["off"]
    assert texts(complete("/f m t", 6, CTX)) == ["toggle"]
    assert texts(complete("/f mute o", 10, CTX)) == ["on", "off"]
    assert texts(complete("/fm x", 5, CTX)) == []


def test_full_words_after_space():
    result = complete("/f ", 3, CTX)
    items = texts(result)
    assert "go" in items
    assert "help" in items
    assert "workspace" in items
    assert "engine" in items
    assert meta_of(result, "help") == "command"

    assert texts(complete("/f he", 5, CTX)) == ["help"]
    assert "history" in texts(complete("/f his", 6, CTX))
    assert "list" not in texts(complete("/f his", 6, CTX))
    assert texts(complete("/fryvo he", 9, CTX)) == ["help"]


def test_workspace_names_use_and_close():
    result = complete("/fw use ", 8, CTX)
    assert texts(result) == ["main", "study", "work-2", "secret"]
    assert meta_of(result, "main") == "workspace"
    assert meta_of(result, "secret") == "private workspace"

    assert texts(complete("/fw use st", 10, CTX)) == ["study"]
    assert texts(complete("/fwu st", 7, CTX)) == ["study"]
    assert texts(complete("/fw close ", 10, CTX)) == [
        "main",
        "study",
        "work-2",
        "secret",
    ]
    assert texts(complete("/fwd wo", 7, CTX)) == ["work-2"]
    assert texts(complete("/fws ", 6, CTX)) == [
        "main",
        "study",
        "work-2",
        "secret",
    ]
    assert texts(complete("/fws wo", 8, CTX)) == ["work-2"]
    assert texts(complete("/f workspace sleep st", 23, CTX)) == ["study"]
    assert texts(complete("/fw d ", 7, CTX)) == [
        "main",
        "study",
        "work-2",
        "secret",
    ]
    assert texts(complete("/f workspace use st", 19, CTX)) == ["study"]
    assert texts(complete("/f session close st", 20, CTX)) == ["study"]
    assert texts(complete("/f w use st", 11, CTX)) == ["study"]
    # это не контекст аргумента
    assert complete("/fw create ", 11, CTX) == []
    assert complete("/fw list ", 9, CTX) == []


def test_engines_and_aliases():
    result = complete("/fe set ", 8, CTX)
    items = texts(result)
    for engine in CTX["engines"]:
        assert engine in items
    for alias in CTX["aliases"]:
        assert alias in items
    assert meta_of(result, "google") == "engine"
    assert meta_of(result, "ddg") == "alias \u2192 duckduckgo"

    assert texts(complete("/fe set dd", 10, CTX)) == ["ddg"]
    assert texts(complete("/fes du", 7, CTX)) == ["duckduckgo"]
    assert texts(complete("/fe del go", 10, CTX)) == ["google"]
    assert texts(complete("/fed y", 6, CTX)) == ["yandex", "y"]
    assert texts(complete("/fe set g", 9, CTX)) == ["google", "g"]
    assert texts(complete("/f e set b", 11, CTX)) == ["bing", "b"]
    assert texts(complete("/f engine set b", 16, CTX)) == ["bing", "b"]


def test_history_urls_newest_first():
    result = complete("/fg ", 4, CTX)
    assert texts(result) == CTX["history"]
    assert all(meta == "history" for _text, meta in result)

    assert texts(complete("/fg https://ex", 14, CTX)) == [
        "https://example.com/start"
    ]
    assert texts(complete("/fg https://old", 15, CTX)) == [
        "https://old.example/page"
    ]
    assert texts(complete("/f go https://new", 17, CTX)) == [
        "https://new.example/page"
    ]
    assert texts(complete("/fgo https://new", 16, CTX)) == [
        "https://new.example/page"
    ]


def test_cursor_in_the_middle_of_input():
    line = "/fw use stxyz"
    # курсор сразу после "st"
    assert texts(complete(line, 10, CTX)) == ["study"]
    # текст после курсора не учитывается
    assert texts(complete("/fw use stzzz", 10, CTX)) == ["study"]


def test_cyrillic():
    assert complete("привет", 6, CTX) == []
    assert complete("/fg привет", 10, CTX) == []
    ctx = {
        "workspaces": ["main", "учёба"],
        "private": set(),
        "engines": ["google"],
        "aliases": {"яндекс": "yandex"},
        "history": ["https://пример.рф/страница"],
    }
    assert texts(complete("/fw use уч", 10, ctx)) == ["учёба"]
    assert texts(complete("/fe set ян", 10, ctx)) == ["яндекс"]
    assert texts(complete("/fg https://пример", 18, ctx)) == [
        "https://пример.рф/страница"
    ]
    assert complete("/f неизвестно", 12, ctx) == []


def test_word_start():
    assert word_start("/f", 2) == 0
    assert word_start("/fw use st", 10) == 8
    assert word_start("/fw use ", 8) == 8
    assert word_start("abc", 999) == 0
    assert word_start("abc", -5) == 0


def test_adblock_and_ram_argument_completion():
    assert texts(complete("/fa ", 4, CTX)) == [
        "on", "off", "status", "reload", "sub"
    ]
    assert texts(complete("/fa o", 5, CTX)) == ["on", "off"]
    assert texts(complete("/f adblock r", 13, CTX)) == ["reload"]
    assert complete("/fa on ", 7, CTX) == []

    assert texts(complete("/fram ", 6, CTX)) == ["on", "off", "status"]
    assert texts(complete("/f ram s", 9, CTX)) == ["status"]
    assert complete("/f ram off ", 11, CTX) == []


def test_lowram_and_play_completion():
    assert "/flowram" in texts(complete("/flow", 5, CTX))
    assert set(texts(complete("/f lowram ", 11, CTX))) == {
        "on", "off", "auto", "status"
    }
    assert "/fplay" in texts(complete("/fp", 3, CTX))
