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

"""Цвета и подсветка для терминала FRYVO.

Цвета включаются, только если вывод идёт в настоящий терминал. Отключить:
NO_COLOR=1 (общепринятый способ) или FRYVO_COLOR=0. В файл и в пайп
цвета не попадают.
"""
import os
import re
import sys


def _enabled():
    if os.environ.get("NO_COLOR") or os.environ.get("FRYVO_COLOR") == "0":
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    return sys.stdout.isatty()


ENABLED = _enabled()

# Для приглашения ввода (prompt) readline должен знать, какие символы
# невидимые: их оборачивают в \001 ... \002. Без readline так делать нельзя.
try:
    import readline  # noqa: F401
    _HAS_READLINE = True
except ImportError:
    _HAS_READLINE = False

RESET = "\033[0m"

# Яркие фиксированные оттенки (256 цветов), чтобы не зависеть от темы терминала.
STYLES = {
    "green": "1;38;5;84",     # #5fff87 верные команды, активное, успех
    "cyan": "38;5;81",        # #5fd7ff <аргументы>, имя пространства
    "yellow": "1;38;5;227",   # #ffff5f заголовки, названия команд, подсказки
    "red": "1;38;5;203",      # #ff5f5f ошибки и неверный ввод
    "magenta": "38;5;207",    # #ff5fff приватное
    "blue": "4;38;5;75",      # #5fafff ссылки
    "dim": "38;5;245",        # #8a8a8a необязательное, номера
}


def paint(text, style):
    if not ENABLED or not text:
        return text
    return f"\033[{STYLES[style]}m{text}{RESET}"


def rl(text, style):
    """Как paint, но безопасно для prompt в input() с readline."""
    if not ENABLED or not text:
        return text
    start, end = f"\033[{STYLES[style]}m", RESET
    if _HAS_READLINE:
        start, end = f"\001{start}\002", f"\001{end}\002"
    return f"{start}{text}{end}"


# ---------- обычный вывод ----------
_ERR = re.compile(r"^(Error|IPC Error|Browser Error|Unknown|Invalid|Missing argument|Failed)")
_URL = re.compile(r"https?://[^\s)]+")
_NUMBERED = re.compile(r"^(\s+\d+)(\s{2})(\S.*)$")


def _decorate_line(line):
    if _ERR.match(line):
        return paint(line, "red")
    if line.startswith("Usage:"):
        return paint("Usage:", "yellow") + line[len("Usage:"):]
    m = _NUMBERED.match(line)
    if m:  # строки истории: "   12  https://..."
        line = paint(m.group(1), "dim") + m.group(2) + m.group(3)
    line = _URL.sub(lambda mm: paint(mm.group(0), "blue"), line)
    if line.startswith("● "):
        line = paint("●", "green") + line[1:]
    return line.replace("(private)", paint("(private)", "magenta"))


def decorate(text):
    if not ENABLED:
        return text
    return "\n".join(_decorate_line(line) for line in text.split("\n"))


# ---------- справка ----------
_HELP_TOKEN = re.compile(
    r"""
    (?P<cmd>(?i:/(?:fryvo|f)[a-z0-9]*))  # /f, /fryvo, /fb, /f3b
  | (?P<key>\[[A-Za-z]\])                # [g] - короткая буква
  | (?P<arg><[^>\n]+>)                   # <url>
  | (?P<opt>\[[^\]\n]*\])               # [all], [name] - необязательное
  | (?P<word>\b[A-Z]{2,}\b)             # названия команд капсом
    """,
    re.X,
)
_NOT_COMMANDS = {"URL", "OK", "RU", "FRYVO"}


def highlight_help(text):
    out = []
    for line in text.split("\n"):
        if not line.strip():
            out.append(line)
            continue
        if not line.startswith(" "):  # заголовок раздела
            out.append(paint(line, "yellow"))
            continue
        has_cmd = "/F" in line

        def repl(m, has_cmd=has_cmd):
            kind, s = m.lastgroup, m.group(0)
            if kind == "cmd":
                return paint(s, "green")
            if kind == "key":
                return paint(s, "green")
            if kind == "arg":
                return paint(s, "cyan")
            if kind == "opt":
                return paint(s, "dim")
            if has_cmd and s not in _NOT_COMMANDS:
                return paint(s, "yellow")
            return s

        out.append(_HELP_TOKEN.sub(repl, line))
    return "\n".join(out)
