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

"""Разбор команд в стиле vim: /fx, /fbb, /f3b, /fes ddg, ...

parse(line) превращает строку в список команд, где каждая команда --
список слов в старом полном синтаксисе, например ["engine", "set", "ddg"].
Так существующий обработчик команд менять не нужно.

Возвращает:
  None  -- строка не начинается с /f или /fryvo (это не команда)
  []    -- голый /f без команды
  [[...], [...]] -- одна или несколько команд
"""
import re


class ParseError(ValueError):
    pass


# Вид аргумента: None -- без аргумента, "arg" -- обязателен, "opt" -- необязателен
COMMANDS = {
    "g": ("go", "arg"),
    "o": ("open", "arg"),
    "p": ("profile", "opt"),
    "s": ("search", "opt"),
    "b": ("back", None),
    "f": ("forward", None),
    "r": ("reload", None),
    "u": ("hardreload", None),
    "t": ("stop", None),
    "m": ("mute", "opt"),
    "n": ("find", "opt"),
    "z": ("zoom", "opt"),
    "i": ("status", None),
    "h": ("help", None),
    "v": ("version", None),
    "x": ("exit", None),
    "a": ("adblock", "opt"),
}

GROUPS = {
    "k": ("bookmark", {
        "a": ("add", "arg"),
        "l": ("list", None),
        "g": ("go", "arg"),
        "d": ("del", "arg"),
        "c": ("clear", None),
        "x": ("export", "opt"),   # файл необязателен: путь по умолчанию
        "i": ("import", "arg"),
        "r": ("rename", "arg"),
    }),
    "e": ("engine", {
        "l": ("list", None),
        "s": ("set", "arg"),
        "a": ("add", "arg"),
        "d": ("del", "arg"),
    }),
    "w": ("workspace", {
        "c": ("create", "arg"),
        "l": ("list", None),
        "u": ("use", "arg"),
        "d": ("close", "arg"),
        "s": ("sleep", "arg"),
        "p": ("private", "opt"),
    }),
    "y": ("history", {
        "l": ("list", "opt"),
        "g": ("go", "arg"),
        "c": ("clear", "opt"),
        "d": ("del", "arg"),
        "f": ("find", "arg"),
    }),
    "d": ("download", {
        "l": ("list", "opt"),
        "c": ("cancel", "opt"),
        "o": ("open", "opt"),
        "r": ("retry", "opt"),
    }),
}

# Полные слова имеют приоритет над цепочкой букв: /f help, /f engine set ddg
FULL_WORDS = {
    "go", "open", "profile", "search", "back", "forward", "reload", "engine",
    "history", "session", "workspace", "status", "help", "version", "exit",
    "find", "zoom", "bookmark", "stop", "hardreload", "mute", "download",
    "vault", "adblock", "ram", "memory", "lowram", "play", "perm",
    "permissions", "clear",
}

_PREFIX = re.compile(r"^/(fryvo(?=\s|$)|f)", re.IGNORECASE)
_MAX_REPEAT = 1000


def parse(line):
    line = line.strip()
    m = _PREFIX.match(line)
    if not m:
        return None
    body = line[m.end():]
    parts = body.split(None, 1)
    if not parts:
        return []
    head = parts[0]
    rest = parts[1] if len(parts) > 1 else ""
    if head.lower() in FULL_WORDS:
        return [body.split()]
    return _parse_chain(head.lower(), rest.strip())


def _take_sub(subs, rest, group):
    """Подкоманда из следующего слова: /f e s ddg или /f e set ddg."""
    words = rest.split(None, 1)
    if not words:
        raise ParseError(f"{group}: нужна подкоманда ({', '.join(subs)})")
    word = words[0].lower()
    tail = words[1] if len(words) > 1 else ""
    if word in subs:
        return word, tail
    for letter, (name, _kind) in subs.items():
        if word == name:
            return letter, tail
    raise ParseError(f"{group}: неизвестная подкоманда: {word}")


def _parse_chain(head, rest):
    result = []
    i = 0
    while i < len(head):
        j = i
        while j < len(head) and head[j].isdigit():
            j += 1
        if j > i:
            try:
                count = int(head[i:j])
            except ValueError:
                raise ParseError("слишком большое число повторов") from None
        else:
            count = 1
        if count < 1:
            raise ParseError("число повторов должно быть больше нуля")
        if count > _MAX_REPEAT:
            raise ParseError(f"слишком много повторов (максимум {_MAX_REPEAT})")
        i = j
        if i >= len(head):
            raise ParseError("после числа нужна команда")

        ch = head[i]
        i += 1
        if ch in COMMANDS:
            name, kind = COMMANDS[ch]
            names = [name]
        elif ch in GROUPS:
            group, subs = GROUPS[ch]
            if i < len(head):
                sub = head[i]
                i += 1
                if sub not in subs:
                    raise ParseError(f"{group}: неизвестная подкоманда: {sub}")
            else:
                sub, rest = _take_sub(subs, rest, group)
            sub_name, kind = subs[sub]
            names = [group, sub_name]
        else:
            raise ParseError(f"неизвестная команда: {ch}")

        if kind is None:
            for _ in range(count):
                result.append(list(names))
            continue

        label = " ".join(names)
        if count != 1:
            raise ParseError(f"{label}: число повторов нельзя с аргументом")
        if i < len(head):
            raise ParseError(f"{label}: команда с аргументом должна быть последней")
        args = rest.split()
        if kind == "arg" and not args:
            raise ParseError(f"{label}: нужен аргумент")
        result.append(names + args)
        rest = ""

    if rest:
        raise ParseError(f"лишние аргументы: {rest}")
    return result
