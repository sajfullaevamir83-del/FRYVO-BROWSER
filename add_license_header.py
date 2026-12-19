#!/usr/bin/env python3
"""Вставляет GPL v3 заголовок в начало всех .py файлов проекта.

Запуск из корня репозитория:
    python3 add_license_header.py НИК            # применить
    python3 add_license_header.py НИК --dry-run  # только показать, что изменится

Безопасно запускать повторно: файлы, где заголовок уже есть, пропускаются.
Пустые файлы (например, пустой __init__.py) не трогаются.
Шебанг (#!) и строка кодировки остаются в самом верху.
"""
import sys
from pathlib import Path

PROJECT = "FORGE Browser Terminal Edition"
YEAR = "2026"
SKIP_DIRS = {".git", "venv", ".venv", "__pycache__", "build", "dist", "node_modules"}
MARKER = "GNU General Public License"

TEMPLATE = """\
# {project}
# Copyright (C) {year} {author}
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

"""


def process(path, header, dry):
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return "пусто, пропущен"
    if MARKER in "\n".join(text.splitlines()[:25]):
        return "заголовок уже есть"

    lines = text.splitlines(keepends=True)
    keep = []  # шебанг и кодировка должны остаться на первых двух строках
    while lines and len(keep) < 2 and (
        lines[0].startswith("#!") or "coding" in lines[0][:30] and lines[0].startswith("#")
    ):
        keep.append(lines.pop(0))

    new_text = "".join(keep) + header + "".join(lines)
    if not dry:
        path.write_text(new_text, encoding="utf-8")
    return "добавлен"


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in sys.argv
    if not args:
        sys.exit("Укажи имя автора: python3 add_license_header.py НИК")
    author = " ".join(args)
    header = TEMPLATE.format(project=PROJECT, year=YEAR, author=author)

    root = Path(".")
    files = sorted(
        p for p in root.rglob("*.py")
        if not (set(p.parts) & SKIP_DIRS) and p.name != Path(__file__).name
    )
    for p in files:
        print(f"{p}: {process(p, header, dry)}")
    print(f"\nГотово ({'пробный запуск' if dry else 'изменения записаны'}), файлов: {len(files)}")


if __name__ == "__main__":
    main()
