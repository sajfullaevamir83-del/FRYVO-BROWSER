# FRYVO Browser Terminal Edition
# Copyright (C) 2026 FORGENYX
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

"""Ввод команд с подсветкой «на лету» (prompt_toolkit).

Пока ты печатаешь, строка раскрашивается: префикс /F, буквы команд,
подкоманды, аргументы, ссылки. Неизвестная буква или лишнее подчёркивается
красным. Серым дописывается подсказка из истории (→ принимает её).

Если prompt_toolkit не установлен или вывод не в терминале, create_reader()
возвращает None, и FRYVO работает через обычный input() с readline.
"""
import os
import re

from fryvo.core import colors
from fryvo.core.cmdparse import COMMANDS, GROUPS, FULL_WORDS

_PREFIX = re.compile(r"^/(fryvo(?=\s|$)|f)", re.IGNORECASE)

# Полное слово группы -> буква группы в GROUPS
_FULL_GROUPS = {"engine": "e", "history": "y", "workspace": "w", "session": "w"}

HISTORY_FILE = os.path.expanduser("~/.local/state/fryvo/history_input")

# Те же цвета, что и в colors.py, в формате prompt_toolkit
PT_STYLE = {
    "prefix": "bold #ff8700",
    "word": "#ffd75f",
    "group": "bold #ffd75f",
    "key": "bold #5fd787",
    "count": "#d787ff",
    "arg": "#5fd7d7",
    "url": "underline #5fafff",
    "error": "underline #ff5f5f",
}
PT_PROMPT = {
    "orange": "bold #ff8700",
    "green": "#5fd787",
    "cyan": "#5fd7d7",
    "yellow": "#ffd75f",
    "red": "bold #ff5f5f",
    "magenta": "#d787ff",
    "blue": "underline #5fafff",
    "dim": "#808080",
}


def _args(rest):
    return [("" if t.isspace() else "class:arg", t) for t in re.findall(r"\s+|\S+", rest)]


def _sub_style(word, subs):
    low = word.lower()
    ok = low in subs or any(low == name for name, _kind in subs.values())
    return "class:key" if ok else "class:error"


def _rest_with_sub(rest, subs):
    """Первое слово после группы - подкоманда, дальше аргументы."""
    m = re.match(r"(\s*)(\S+)(.*)$", rest, re.S)
    if not m:
        return [("", rest)] if rest else []
    ws, word, tail = m.groups()
    frags = [("", ws)] if ws else []
    frags.append((_sub_style(word, subs), word))
    return frags + _args(tail)


def _chain(head):
    """Цепочка букв (/fbb, /f3b, /fes). Возвращает (куски, подкоманды группы,
    если группа указана без подкоманды)."""
    frags, pending, i = [], None, 0
    while i < len(head):
        ch, low = head[i], head[i].lower()
        i += 1
        if ch.isdigit():
            frags.append(("class:count", ch))
        elif low in COMMANDS:
            frags.append(("class:key", ch))
            if COMMANDS[low][1] is not None and i < len(head):
                # команда с аргументом должна быть последней
                frags.append(("class:error", head[i:]))
                break
        elif low in GROUPS:
            frags.append(("class:group", ch))
            subs = GROUPS[low][1]
            if i < len(head):
                sub = head[i]
                i += 1
                frags.append((_sub_style(sub, subs), sub))
                if sub.lower() in subs and subs[sub.lower()][1] is not None and i < len(head):
                    frags.append(("class:error", head[i:]))
                    break
            else:
                pending = subs
        else:
            frags.append(("class:error", ch))
    return frags, pending


def highlight_line(text, search_mode=False):
    """Список (стиль, текст), который в сумме даёт ровно исходную строку."""
    if not text:
        return [("", "")]
    stripped = text.lstrip()
    lead = text[: len(text) - len(stripped)]
    m = _PREFIX.match(stripped)
    if not m:
        if stripped.startswith("/"):
            return [("class:error", text)]  # префикс должен быть /F или /FRYVO
        if search_mode:
            return [("", text)]  # поисковый запрос
        if "." in stripped and " " not in stripped:
            return [("class:url", text)]
        return [("", text)]

    frags = [("", lead)] if lead else []
    frags.append(("class:prefix", m.group(0)))
    body = stripped[m.end():]
    ws = re.match(r"\s*", body).group(0)
    if ws:
        frags.append(("", ws))
    body = body[len(ws):]
    if not body:
        return frags

    head = re.match(r"\S+", body).group(0)
    rest = body[len(head):]
    low = head.lower()
    if low in FULL_WORDS:
        frags.append(("class:word", head))
        if low in _FULL_GROUPS:
            return frags + _rest_with_sub(rest, GROUPS[_FULL_GROUPS[low]][1])
        return frags + _args(rest)

    chain, pending = _chain(head)
    frags += chain
    if pending:
        return frags + _rest_with_sub(rest, pending)
    return frags + _args(rest)


def create_reader(is_search, **session_kwargs):
    """Возвращает read(prompt_parts) -> str или None, если подсветка недоступна."""
    if not colors.ENABLED:
        return None
    try:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
        from prompt_toolkit.history import FileHistory
        from prompt_toolkit.lexers import Lexer
        from prompt_toolkit.styles import Style
    except ImportError:
        return None

    class FryvoLexer(Lexer):
        def lex_document(self, document):
            frags = highlight_line(document.text, is_search())

            def get_line(lineno):
                return frags if lineno == 0 else [("", document.lines[lineno])]

            return get_line

    try:
        os.makedirs(os.path.dirname(HISTORY_FILE), exist_ok=True)
        session = PromptSession(
            history=FileHistory(HISTORY_FILE),
            auto_suggest=AutoSuggestFromHistory(),
            lexer=FryvoLexer(),
            style=Style.from_dict({**PT_STYLE, "auto-suggestion": "#6c6c6c"}),
            **session_kwargs,
        )
    except Exception:
        return None

    def read(prompt_parts):
        fragments = [(PT_PROMPT[style], text) for style, text in prompt_parts]
        return session.prompt(fragments)

    return read
