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

from fryvo.core.cmdparse import ParseError, parse


def test_non_command_returns_none():
    assert parse("example.com") is None
    assert parse("hello world") is None
    assert parse("/x something") is None
    assert parse("") is None


def test_bare_prefix_returns_empty_list():
    assert parse("/f") == []
    assert parse("/F") == []
    assert parse("/fryvo") == []
    assert parse("/FRYVO") == []


def test_single_letter_commands():
    assert parse("/fg example.com") == [["go", "example.com"]]
    assert parse("/fb") == [["back"]]
    assert parse("/ff") == [["forward"]]
    assert parse("/fr") == [["reload"]]
    assert parse("/fi") == [["status"]]
    assert parse("/fh") == [["help"]]
    assert parse("/fv") == [["version"]]
    assert parse("/fx") == [["exit"]]
    assert parse("/fp") == [["profile"]]
    assert parse("/fo https://ya.ru") == [["open", "https://ya.ru"]]


def test_chains_and_repeats():
    assert parse("/fbb") == [["back"], ["back"]]
    assert parse("/f3b") == [["back"], ["back"], ["back"]]
    assert parse("/fbr") == [["back"], ["reload"]]
    assert parse("/f2bg example.com") == [["back"], ["back"], ["go", "example.com"]]
    assert parse("/f10b") == [["back"]] * 10


def test_groups_short_and_long_forms():
    assert parse("/fes ddg") == [["engine", "set", "ddg"]]
    assert parse("/f e set ddg") == [["engine", "set", "ddg"]]
    assert parse("/f engine set ddg") == [["engine", "set", "ddg"]]
    assert parse("/fwl") == [["workspace", "list"]]
    assert parse("/fwp") == [["workspace", "private"]]
    assert parse("/fw private") == [["workspace", "private"]]
    assert parse("/fw use study") == [["workspace", "use", "study"]]
    assert parse("/fws study") == [["workspace", "sleep", "study"]]
    assert parse("/f workspace sleep study") == [
        ["workspace", "sleep", "study"]
    ]
    assert parse("/fyg 3") == [["history", "go", "3"]]
    assert parse("/fyc all") == [["history", "clear", "all"]]
    assert parse("/fhistory list") == [["history", "list"]]


def test_full_words():
    assert parse("/f help") == [["help"]]
    assert parse("/f lowram on") == [["lowram", "on"]]
    assert parse("/f play 480 https://youtu.be/x") == [
        ["play", "480", "https://youtu.be/x"]
    ]
    assert parse("/f help extra") == [["help", "extra"]]
    assert parse("/F GO example.com") == [["GO", "example.com"]]
    assert parse("/fryvo workspace list") == [["workspace", "list"]]


def test_bookmark_short_and_full_forms():
    assert parse("/fka example.com") == [["bookmark", "add", "example.com"]]
    assert parse("/fka example.com My Page") == [
        ["bookmark", "add", "example.com", "My", "Page"]
    ]
    assert parse("/fkl") == [["bookmark", "list"]]
    assert parse("/fkg 1") == [["bookmark", "go", "1"]]
    assert parse("/fkd 2") == [["bookmark", "del", "2"]]
    assert parse("/fkc") == [["bookmark", "clear"]]
    assert parse("/f bookmark list") == [["bookmark", "list"]]
    assert parse("/F BOOKMARK ADD example.com") == [
        ["BOOKMARK", "ADD", "example.com"]
    ]
    assert parse("/f k list") == [["bookmark", "list"]]


def test_bookmark_export_import_forms():
    assert parse("/fkx ~/marks.json") == [["bookmark", "export", "~/marks.json"]]
    assert parse("/fkx") == [["bookmark", "export"]]  # путь по умолчанию
    assert parse("/fki marks.json") == [["bookmark", "import", "marks.json"]]
    assert parse("/f bookmark export out.json") == [
        ["bookmark", "export", "out.json"]
    ]
    assert parse("/f k import in.json") == [["bookmark", "import", "in.json"]]
    assert parse("/f bookmark import") == [["bookmark", "import"]]
    assert parse("/F BOOKMARK EXPORT out.json") == [
        ["BOOKMARK", "EXPORT", "out.json"]
    ]


def test_download_list_forms():
    assert parse("/fdl") == [["download", "list"]]
    assert parse("/fdl all") == [["download", "list", "all"]]
    assert parse("/f d list") == [["download", "list"]]
    assert parse("/f download list") == [["download", "list"]]
    assert parse("/f download list all") == [["download", "list", "all"]]
    assert parse("/F DOWNLOAD LIST") == [["DOWNLOAD", "LIST"]]
    assert parse("/f download") == [["download"]]
    assert parse("/fdownload") == [["download"]]


def test_short_commands_for_find_zoom_hardreload():
    assert parse("/fn hello world") == [["find", "hello", "world"]]
    assert parse("/fn") == [["find"]]
    assert parse("/fn next") == [["find", "next"]]
    assert parse("/f find clear") == [["find", "clear"]]
    assert parse("/fz") == [["zoom"]]
    assert parse("/fz in") == [["zoom", "in"]]
    assert parse("/fz 150") == [["zoom", "150"]]
    assert parse("/f zoom out") == [["zoom", "out"]]
    assert parse("/fu") == [["hardreload"]]
    assert parse("/f u") == [["hardreload"]]
    assert parse("/f hardreload") == [["hardreload"]]


def test_stop_and_hard_reload():
    assert parse("/ft") == [["stop"]]
    assert parse("/f stop") == [["stop"]]
    assert parse("/F STOP") == [["STOP"]]
    assert parse("/f reload hard") == [["reload", "hard"]]
    assert parse("/F RELOAD HARD") == [["RELOAD", "HARD"]]
    assert parse("/f hardreload") == [["hardreload"]]
    assert parse("/frt") == [["reload"], ["stop"]]


def test_mute_short_and_full_forms():
    assert parse("/fm") == [["mute"]]
    assert parse("/fm on") == [["mute", "on"]]
    assert parse("/fm off") == [["mute", "off"]]
    assert parse("/f mute toggle") == [["mute", "toggle"]]
    assert parse("/F MUTE ON") == [["MUTE", "ON"]]
    assert parse("/f m off") == [["mute", "off"]]
    assert parse("/fbm") == [["back"], ["mute"]]


def test_find_full_word():
    assert parse("/F FIND hello world") == [["FIND", "hello", "world"]]
    assert parse("/f find next") == [["find", "next"]]
    assert parse("/ffind clear") == [["find", "clear"]]
    assert parse("/F FIND") == [["FIND"]]


def test_zoom_full_word():
    assert parse("/F ZOOM IN") == [["ZOOM", "IN"]]
    assert parse("/f zoom 150") == [["zoom", "150"]]
    assert parse("/fzoom out") == [["zoom", "out"]]
    assert parse("/F ZOOM RESET") == [["ZOOM", "RESET"]]


def test_search_keeps_query_words():
    assert parse("/fs как работает dns") == [["search", "как", "работает", "dns"]]
    assert parse("/fs") == [["search"]]


def test_group_without_subcommand_in_rest():
    assert parse("/fe set ddg") == [["engine", "set", "ddg"]]
    assert parse("/fy list") == [["history", "list"]]


@pytest.mark.parametrize(
    "line",
    [
        "/fg",              # обязателен аргумент
        "/fes",             # подкоманда требует аргумент
        "/fq",              # неизвестная буква
        "/fez",             # неизвестная подкоманда группы
        "/f2g example.com", # повтор с аргументом
        "/f0b",             # повтор меньше 1
        "/f3",              # число без команды
        "/fd",              # группа download без подкоманды
        "/fdx",             # неизвестная подкоманда download
        "/fki",             # import требует файл
        "/fdlz",            # list с аргументом должен быть последним
    ],
)
def test_parse_errors(line):
    with pytest.raises(ParseError):
        parse(line)


def test_argument_words_are_kept_as_separate_tokens():
    assert parse("/fg a b c") == [["go", "a", "b", "c"]]


def test_command_with_argument_must_be_last_in_chain():
    with pytest.raises(ParseError):
        parse("/fgb")
    with pytest.raises(ParseError):
        parse("/fesb")
    with pytest.raises(ParseError):
        parse("/fgs example.com")


def test_adblock_and_ram_forms():
    assert parse("/fa") == [["adblock"]]
    assert parse("/fa on") == [["adblock", "on"]]
    assert parse("/fa off") == [["adblock", "off"]]
    assert parse("/fa status") == [["adblock", "status"]]
    assert parse("/fa reload") == [["adblock", "reload"]]
    assert parse("/f adblock on") == [["adblock", "on"]]
    assert parse("/F ADBLOCK OFF") == [["ADBLOCK", "OFF"]]
    assert parse("/fadblock") == [["adblock"]]

    assert parse("/fram") == [["ram"]]
    assert parse("/f ram") == [["ram"]]
    assert parse("/f ram off") == [["ram", "off"]]
    assert parse("/f memory") == [["memory"]]
    assert parse("/F RAM STATUS") == [["RAM", "STATUS"]]


def test_huge_repeat_count_is_rejected_instead_of_hanging():
    with pytest.raises(ParseError):
        parse("/f" + "9" * 5000 + "b")
    with pytest.raises(ParseError):
        parse("/f1001b")
    assert parse("/f1000b") == [["back"]] * 1000
