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

import sys

import pytest

from fryvo.core import colors
from fryvo.core.inputline import PT_STYLE, create_reader, highlight_line


def style_of(frags, text):
    """Стиль фрагмента, содержащего ровно text."""
    for style, part in frags:
        if part == text:
            return style
    raise AssertionError(f"no fragment {text!r} in {frags!r}")


@pytest.mark.parametrize(
    "line, search_mode",
    [
        ("", False),
        ("/f", False),
        ("/fbb", False),
        ("/f3b", False),
        ("/fg example.com", False),
        ("/fes ddg", False),
        ("/ft", False),
        ("/fu", False),
        ("/fn hello world", False),
        ("/fz in", False),
        ("/f reload hard", False),
        ("/fm on", False),
        ("/f mute off", False),
        ("/fka example.com My Page", False),
        ("/f bookmark list", False),
        ("/fkx ~/marks.json", False),
        ("/f bookmark import in.json", False),
        ("/fdl", False),
        ("/f d list all", False),
        ("/f download list", False),
        ("/f engine set ddg", False),
        ("/fengine set ddg", False),
        ("/fhelp", False),
        ("/fzzz", False),
        ("/fgb", False),
        ("/fesb", False),
        ("  /fg  site.com", False),
        ("/f g", False),
        ("example.com", False),
        ("/other", False),
        ("просто текст", True),
        ("/", False),
        ("/fryvo status", False),
    ],
)
def test_fragments_reconstruct_original(line, search_mode):
    frags = highlight_line(line, search_mode)
    assert "".join(part for _, part in frags) == line


def test_prefix_and_command_styles():
    frags = highlight_line("/fg example.com")
    assert style_of(frags, "/f") == "class:prefix"
    assert style_of(frags, "g") == "class:key"
    assert style_of(frags, "example.com") == "class:arg"


def test_count_and_group_styles():
    frags = highlight_line("/f3b")
    assert style_of(frags, "3") == "class:count"
    assert style_of(frags, "b") == "class:key"

    frags = highlight_line("/fes ddg")
    assert style_of(frags, "e") == "class:group"
    assert style_of(frags, "s") == "class:key"
    assert style_of(frags, "ddg") == "class:arg"

    # группа download и её подкоманда list
    frags = highlight_line("/f d list all")
    assert style_of(frags, "d") == "class:group"
    assert style_of(frags, "list") == "class:key"
    assert style_of(frags, "all") == "class:arg"

    frags = highlight_line("/fdl")
    assert style_of(frags, "d") == "class:group"
    assert style_of(frags, "l") == "class:key"


def test_unknown_command_is_error():
    assert style_of(highlight_line("/fq"), "q") == "class:error"
    assert style_of(highlight_line("/fesb"), "b") == "class:error"
    assert highlight_line("/other") == [("class:error", "/other")]


def test_url_and_search_mode():
    assert style_of(highlight_line("example.com"), "example.com") == "class:url"
    assert highlight_line("hello world", search_mode=True) == [("", "hello world")]
    assert highlight_line("hello world") == [("", "hello world")]


def test_leading_whitespace_is_preserved():
    frags = highlight_line("  /fb")
    assert frags[0] == ("", "  ")
    assert style_of(frags, "/f") == "class:prefix"


def test_completion_menu_styles_present():
    assert "completion-menu.completion" in PT_STYLE
    assert "completion-menu.completion.current" in PT_STYLE
    assert "completion-menu.meta.completion" in PT_STYLE


def test_create_reader_without_prompt_toolkit(monkeypatch):
    monkeypatch.setattr(colors, "ENABLED", True)
    monkeypatch.setitem(sys.modules, "prompt_toolkit", None)
    assert create_reader(lambda: False, completion_ctx=lambda: {}) is None
