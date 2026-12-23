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

"""Чистое Tab-автодополнение команд FRYVO.

complete(line, cursor, ctx) не зависит от prompt_toolkit и возвращает
список (text, meta), где text заменяет текущее слово (последний токен
перед курсором), а meta -- короткая подпись для меню.

ctx -- словарь (или объект с атрибутами):
  workspaces -- имена всех рабочих пространств, включая приватные;
  private    -- множество/список приватных имён;
  engines    -- имена движков поиска;
  aliases    -- {алиас: имя движка};
  history    -- URL текущего пространства, свежие сверху.
"""
import re

from fryvo.core.cmdparse import COMMANDS, GROUPS, FULL_WORDS

_PREFIX = re.compile(r"^/(fryvo(?=\s|$)|f)", re.IGNORECASE)

_FULL_GROUPS = {
    "bookmark": "bookmark",
    "engine": "engine",
    "history": "history",
    "workspace": "workspace",
    "session": "workspace",
    "download": "download",
    "vault": "vault",
}
_FULL_KINDS = {name: kind for name, kind in COMMANDS.values()}
_FULL_KINDS.update({
    "find": "arg",
    "zoom": "opt",
    "reload": "opt",
    "mute": "opt",
    "ram": "opt",
    "memory": "opt",
    "lowram": "opt",
    "play": "arg",
    "vault": "opt",
    "perm": "opt",
    "permissions": "opt",
    "clear": "opt",
})

_VAULT_SUBS = {
    "i": ("init", None),
    "a": ("add", "arg"),
    "l": ("list", None),
    "g": ("get", "arg"),
    "c": ("copy", "arg"),
    "d": ("del", "arg"),
    "n": ("gen", "opt"),
    "p": ("passwd", None),
    "k": ("lock", None),
    "x": ("export", "opt"),
    "m": ("import", "arg"),
    "f": ("fill", "opt"),
}

_GROUP_BY_NAME = {
    group_name: subs for group_name, subs in GROUPS.values()
}
_GROUP_BY_NAME["vault"] = _VAULT_SUBS


def _ctx_get(ctx, key, default=None):
    if ctx is None:
        return default
    if isinstance(ctx, dict):
        return ctx.get(key, default)
    return getattr(ctx, key, default)


def _filter_candidates(candidates, token):
    low = token.lower()
    result, seen = [], set()
    for text, meta in candidates:
        if not isinstance(text, str):
            continue
        if low and not text.lower().startswith(low):
            continue
        if text in seen:
            continue
        seen.add(text)
        result.append((text, meta))
    return result


def word_start(line, cursor):
    """Индекс начала слова под курсором (для prompt_toolkit start_position)."""
    cursor = max(0, min(len(line), cursor))
    prefix = line[:cursor]
    m = re.search(r"\S*$", prefix)
    return m.start()


def _complete_command_token(token):
    """/f, /fe, /fes... -- слитная запись префикса и команды."""
    low = token.lower()
    if not low.startswith("/f") or low.startswith("/fryvo"):
        return []
    candidates = []
    for letter, (name, _kind) in COMMANDS.items():
        candidates.append(("/f" + letter, name))
    for letter, (group_name, subs) in GROUPS.items():
        candidates.append(("/f" + letter, group_name))
        for sub_letter, (sub_name, _kind) in subs.items():
            candidates.append(
                ("/f" + letter + sub_letter, f"{group_name} {sub_name}")
            )
    for word in sorted(FULL_WORDS):
        candidates.append(("/f" + word, word))
    return _filter_candidates(candidates, token)


def _resolve_sub(subs, word):
    low = word.lower()
    if low in subs:
        return low
    for letter, (name, _kind) in subs.items():
        if name == low:
            return letter
    return None


def _finish_context(last, extra):
    if last is None:
        return None
    _kind_marker, name, sub, kind = last
    if kind in ("arg", "opt"):
        if extra:
            return None  # аргумент уже введён
        return ("arg", name, sub)
    return None


def _word_context(word, extra):
    low = word.lower()
    if low in _FULL_GROUPS:
        group_name = _FULL_GROUPS[low]
        subs = _GROUP_BY_NAME[group_name]
        if extra:
            sub = _resolve_sub(subs, extra[0])
            if sub is None:
                return None
            sub_name, kind = subs[sub]
            return _finish_context(
                ("cmd", group_name, sub_name, kind), extra[1:]
            )
        return ("sub", group_name, subs)
    if low not in FULL_WORDS:
        return None
    kind = _FULL_KINDS.get(low)
    return _finish_context(("cmd", low, None, kind), extra)


def _chain_context(body, extra):
    if body.lower() in FULL_WORDS:
        return _word_context(body, extra)
    i, last = 0, None
    while i < len(body):
        ch = body[i]
        i += 1
        if ch.isdigit():
            continue
        low = ch.lower()
        if low in COMMANDS:
            name, kind = COMMANDS[low]
            last = ("cmd", name, None, kind)
            continue
        if low in GROUPS:
            group_name, subs = GROUPS[low]
            if i < len(body):
                sub = _resolve_sub(subs, body[i])
                i += 1
                if sub is None:
                    return None
                sub_name, kind = subs[sub]
                last = ("cmd", group_name, sub_name, kind)
                continue
            if extra:
                sub = _resolve_sub(subs, extra[0])
                if sub is None:
                    return None
                sub_name, kind = subs[sub]
                last = ("cmd", group_name, sub_name, kind)
                extra = extra[1:]
            else:
                return ("sub", group_name, subs)
            continue
        return None
    return _finish_context(last, extra)


def _tokens_context(extra):
    """Команда после /f, набранная отдельными словами."""
    if not extra:
        return ("words", None, None)
    i, last = 0, None
    while i < len(extra):
        token = extra[i].lower()
        if token in FULL_WORDS:
            if token in _FULL_GROUPS:
                group_name = _FULL_GROUPS[token]
                subs = _GROUP_BY_NAME[group_name]
                if i + 1 < len(extra):
                    sub = _resolve_sub(subs, extra[i + 1])
                    if sub is None:
                        return None
                    sub_name, kind = subs[sub]
                    last = ("cmd", group_name, sub_name, kind)
                    i += 2
                    if kind == "arg":
                        if i < len(extra):
                            return None
                        return ("arg", group_name, sub_name)
                else:
                    return ("sub", group_name, subs)
            else:
                kind = _FULL_KINDS.get(token)
                last = ("cmd", token, None, kind)
                i += 1
                if kind in ("arg", "opt"):
                    if i < len(extra):
                        return None
                    return ("arg", token, None)
                if i < len(extra):
                    return None
        elif len(token) == 1 and token in GROUPS:
            group_name, subs = GROUPS[token]
            if i + 1 < len(extra):
                sub = _resolve_sub(subs, extra[i + 1])
                if sub is None:
                    return None
                sub_name, kind = subs[sub]
                last = ("cmd", group_name, sub_name, kind)
                i += 2
                if kind == "arg":
                    if i < len(extra):
                        return None
                    return ("arg", group_name, sub_name)
            else:
                return ("sub", group_name, subs)
        elif len(token) == 1 and token in COMMANDS:
            name, kind = COMMANDS[token]
            last = ("cmd", name, None, kind)
            i += 1
            if kind == "arg":
                if i < len(extra):
                    return None
                return ("arg", name, None)
            if i < len(extra):
                return None
        else:
            return None
    return _finish_context(last, [])


def _complete_argument(name, sub, token, ctx):
    if name == "workspace" and sub in ("use", "close", "sleep"):
        workspaces = _ctx_get(ctx, "workspaces", []) or []
        private = set(_ctx_get(ctx, "private", []) or [])
        candidates = [
            (
                ws,
                "private workspace" if ws in private else "workspace",
            )
            for ws in workspaces
        ]
        return _filter_candidates(candidates, token)

    if name == "engine" and sub in ("set", "del"):
        candidates = [
            (engine, "engine")
            for engine in (_ctx_get(ctx, "engines", []) or [])
        ]
        aliases = _ctx_get(ctx, "aliases", {}) or {}
        if isinstance(aliases, dict):
            for alias, target in aliases.items():
                candidates.append((alias, f"alias \u2192 {target}"))
        else:
            for alias in aliases:
                candidates.append((alias, "alias"))
        return _filter_candidates(candidates, token)

    if name == "download" and sub == "list":
        return _filter_candidates([("all", "show every entry")], token)

    if name == "download" and sub in ("cancel", "open", "retry"):
        entries = _ctx_get(ctx, "downloads", []) or []
        candidates = [
            (str(index), entry.get("file", ""))
            for index, entry in enumerate(entries, 1)
            if isinstance(entry, dict)
        ]
        return _filter_candidates(candidates, token)

    if name == "reload" and sub is None:
        return _filter_candidates([("hard", "bypass cache")], token)

    if name == "zoom" and sub is None:
        return _filter_candidates(
            [
                ("in", "zoom in (x1.1)"),
                ("out", "zoom out (/1.1)"),
                ("reset", "reset zoom to 100%"),
            ],
            token,
        )

    if name == "find" and sub is None:
        return _filter_candidates(
            [
                ("next", "next match"),
                ("prev", "previous match"),
                ("clear", "clear highlighting"),
            ],
            token,
        )

    if name == "mute" and sub is None:
        return _filter_candidates(
            [
                ("on", "mute audio"),
                ("off", "unmute audio"),
                ("toggle", "toggle audio"),
            ],
            token,
        )

    if name == "clear" and sub is None:
        return _filter_candidates(
            [
                ("cache", "clear HTTP cache"),
                ("cookies", "clear cookies (optionally one origin)"),
                ("site", "clear cookies and storage of one origin"),
                ("all", "clear cache, cookies and local storage"),
            ],
            token,
        )

    if name in ("perm", "permissions") and sub is None:
        return _filter_candidates(
            [
                ("list", "show saved permissions"),
                ("allow", "allow an origin feature"),
                ("deny", "deny an origin feature"),
                ("clear", "forget saved permissions"),
            ],
            token,
        )

    if name == "adblock" and sub is None:
        return _filter_candidates(
            [
                ("on", "enable ad blocking"),
                ("off", "disable ad blocking"),
                ("status", "show statistics"),
                ("reload", "reload user list"),
                ("sub", "manage lightweight subscriptions"),
            ],
            token,
        )

    if name in ("ram", "memory") and sub is None:
        return _filter_candidates(
            [
                ("on", "show RAM indicator in prompt"),
                ("off", "hide RAM indicator"),
                ("status", "show FRYVO and system RAM"),
            ],
            token,
        )

    if name == "lowram" and sub is None:
        return _filter_candidates(
            [
                ("on", "force low-RAM mode"),
                ("off", "disable low-RAM mode"),
                ("auto", "enable automatically on <= 1.5 GB RAM"),
                ("status", "show low-RAM mode"),
            ],
            token,
        )

    if name in ("go", "open") and sub is None:
        history = _ctx_get(ctx, "history", []) or []
        candidates = [(url, "history") for url in history]
        return _filter_candidates(candidates, token)

    if name == "bookmark" and sub in ("go", "del", "rename"):
        bookmarks = _ctx_get(ctx, "bookmarks", []) or []
        candidates = []
        for index, entry in enumerate(bookmarks, 1):
            if not isinstance(entry, dict):
                continue
            title = entry.get("title") or ""
            url = entry.get("url") or ""
            meta = f"{title} — {url}" if title else url
            candidates.append((str(index), meta))
        return _filter_candidates(candidates, token)

    return []


def complete(line, cursor, ctx=None):
    """Варианты дополнения для строки line в позиции cursor."""
    if not line:
        return []
    cursor = max(0, min(len(line), cursor))
    prefix = line[:cursor]
    m = re.search(r"\S*$", prefix)
    token = m.group(0)
    before = prefix[: m.start()]

    if not token and not before.strip():
        return []

    if not before.strip():
        return _complete_command_token(token)

    words = before.split()
    first = words[0]
    pm = _PREFIX.match(first)
    if not pm:
        return []
    body = first[pm.end():]
    extra = words[1:]

    if not body and not extra:
        candidates = [(word, "command") for word in sorted(FULL_WORDS)]
        return _filter_candidates(candidates, token)

    if body:
        context = _chain_context(body, extra)
    else:
        context = _tokens_context(extra)

    if not context or context[0] == "sub":
        return []
    if context[0] == "words":
        candidates = [(word, "command") for word in sorted(FULL_WORDS)]
        return _filter_candidates(candidates, token)
    _kind, name, sub = context
    return _complete_argument(name, sub, token, ctx)
