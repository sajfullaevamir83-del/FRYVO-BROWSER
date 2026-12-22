# FRYVO Browser — Terminal Edition

**Version 0.5.0-beta** · [Русская версия](README.md)

A terminal browser: pages are rendered in a real QtWebEngine (Chromium) window,
while navigation and control happen from the terminal in a vim-like style
(`/fg example.com`, `/fbb`, `/f3b`, `/fes ddg`).

```
╭──────────────────────────────────────────────────────────────╮
│                         FRYVO                                │
│                  Terminal Web Browser                        │
╰──────────────────────────────────────────────────────────────╯

fryvo[main]> /fg wikipedia.org
fryvo[main]> /fs how dns works
fryvo[main]> /fbb
```

## Features

- **Workspaces** — named browser windows with their own page and history; a
  shared profile (cookies and logins work across all workspaces), with the
  active workspace shown in the prompt. Closing a window does not delete the
  workspace: it stays in `/fwl` asleep — its page is discarded
  (`LifecycleState.Discarded`), not rendered and holding no renderer memory;
  `/fwu <name>` wakes it. A created but never-opened workspace creates no
  window until the first navigation either.
- **Private workspaces** — separate cookies, no history, everything is wiped
  when FRYVO exits; closing a private workspace window immediately wipes its
  cookies/cache and releases its profile (the name stays in the list, and
  reopening starts a clean session). A file downloaded in a private
  workspace is still saved to the downloads folder, but it is not added to
  the shared `/fdl` list; private page URLs are not written to history or to
  normal `daemon.log` messages.
- **Search** — built-in engines (google, duckduckgo, bing, yandex), short
  aliases (`ddg`, `g`, `b`, `y`), custom engines via `/F ENGINE ADD` (a
  built-in engine can be overridden too), engine removal (including built-in
  ones) and the `/FS` search mode. Alias names are reserved.
- **History** — per workspace: list, open, delete an entry, clear.
- **Bookmarks** — one numbered list shared by all workspaces in
  `bookmarks.json`: add with a title, list, open, delete and clear, plus
  JSON export/import (`/fkx`, `/fki`) for moving bookmarks to another
  machine. Only the CLI stores and reads them; the daemon and QtWebEngine
  know nothing about them, so they cost no browser RAM.
- **Downloads** — `/fdl` lists every downloaded file: state mark (✓ done,
  ⚠ interrupted, ✗ cancelled), time, size on disk and the source URL;
  `/fdl all` shows the full history. The daemon maintains the list in
  `downloads.json`, so it is visible from any workspace. Files are saved to
  the system downloads folder (`~/Downloads`); existing files are never
  overwritten.
- **Profile** — name and page language (`Accept-Language`), sign out of all
  accounts. Language changes apply immediately without a restart: the shared
  and private profiles are updated and open pages are reloaded.
- **Vim-like command language** — chained short commands, numeric repeats,
  history-based completion, input and help highlighting.
- **Tab completion** — commands and groups (`/fg`, `/fes`, …), full words,
  workspace names (including private ones), engines and their aliases, and
  URLs from the current workspace history (newest first). The menu opens only
  on Tab, with no suggestions while typing.
- **Find in page** — `/F FIND <text>` (`/fn <text>`), `next`/`prev` and
  `clear`; the CLI prints `Match N of M` or `Not found`.
- **Zoom** — `/F ZOOM IN|OUT|RESET|<N>` (`/fz …`) and `Ctrl++`, `Ctrl+-`,
  `Ctrl+0`; step ×1.1, range 25–500%. The current zoom is shown in `/fi`.
  Each workspace's zoom is saved to disk and restored on the next launch.
- **Page audio** — `/F MUTE [ON|OFF|TOGGLE]` and `Ctrl+M`: muting uses the
  `audioMuted` flag on the already open page, creating no new objects or
  processes; `/fi` shows `Audio: muted`. The mute state also survives a
  daemon restart.
- **Ad blocker** — `/F ADBLOCK [ON|OFF|STATUS|RELOAD]` (`/fa`), enabled by
  default. The daemon intercepts QtWebEngine network requests and blocks
  known ad/tracker domains, ad paths (`/ads/`, `pagead`, etc.) and scripts
  before they are downloaded, so banners cost no RAM or traffic. The list is
  built in; an optional `~/.config/fryvo/adblock.txt` adds one domain or
  `/path/` per line. The setting is stored in `config.json` and works in
  private workspaces. Top-level page navigation is never blocked.
- **RAM indicator** — `RAM 312M` after the workspace name in the prompt;
  `/F RAM [ON|OFF|STATUS]` (`/f memory`) shows the combined memory (PSS, so
  shared pages are counted once; RSS is the fallback) of the daemon and its
  `QtWebEngineProcess` children, free system memory, and toggles the
  indicator. Its color is green, yellow below 20% free and red below 10%.
  `/fi` also reports RAM.
- **Stop and hard reload** — `/F STOP` (`/ft`) stops page loading,
  `/F RELOAD HARD`, `/F HARDReload` (`/fu`) and `Ctrl+Shift+R` reload it
  bypassing the cache. These use the existing page's standard `WebAction`s,
  so no new windows or renderer processes are created.
- **Fullscreen** — F11 and the player button on web pages.
- **Low memory usage** — one renderer process for all workspaces, with
  GPU/WebGL, spell checking and Chromium background services disabled; a
  hidden or closed window discards its page (`LifecycleState.Discarded`) and
  restores it when shown. `Ctrl+C` exits only the terminal; the daemon keeps
  running. `/F EXIT` closes everything.

## Requirements and compatibility

- Linux with a graphical session (X11 or Wayland) is the officially supported
  platform. The daemon talks to the CLI over a Unix socket.
- Python 3.10+.
- PyQt6, PyQt6-WebEngine, prompt_toolkit (installed automatically).

FRYVO targets Linux and works on distributions and architectures for which
`PyQt6-WebEngine` wheels exist (x86_64, aarch64, etc.). No separate build is
needed: Python, a venv and the system Qt/Chromium libraries are enough.

**Windows and macOS are not officially supported.** The code uses a Unix
socket, the bash script `run.sh` and XDG paths; on Windows this will not work
without rewriting the IPC layer and the setup script. On macOS the Unix parts
are theoretically compatible, but the project has not been tested there.

**Data is not synchronized between devices automatically.** Settings, history
and profiles are local to each machine. To move bookmarks, use export/import
(`/fkx marks.json` and `/fki marks.json`) and copy the file to the other
device by any means. History and settings can be moved manually by copying the
corresponding directories from the table below.

## Installation and running

```bash
git clone <repository-url> FRYVO-BROWSER
cd FRYVO-BROWSER
./run.sh
```

On first launch `run.sh` creates a `venv` inside the project and installs the
dependencies from `requirements.txt`. It can be started from any directory:
`bash /path/to/FRYVO-BROWSER/run.sh`.

Manual setup:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. python3 -m fryvo.cli
```

## Quick start

| Command | What it does |
| --- | --- |
| `example.com` | open an address (URLs are detected automatically; plain text is not searched — use `/fs`) |
| `/fg example.com` | go to an address (`/F GO`) |
| `/fs query` | search with the current engine; `/fs` without a query enters search mode |
| `/fb`, `/ff`, `/fr` | back, forward, reload |
| `/ft`, `/fu`, `/f reload hard` | stop loading; reload bypassing the cache (also `Ctrl+Shift+R`) |
| `/fbb`, `/f3b`, `/fbr` | chains: back twice, back 3 times, back and reload |
| `/fn text`, `/f find text` | find text on the page |
| `/fn next`, `/fn prev`, `/fn clear` | next/previous match, clear highlighting |
| `/fz in`, `/fz out`, `/fz reset`, `/fz 150` | page zoom (25–500%); also `Ctrl++`, `Ctrl+-`, `Ctrl+0` |
| `/fm on`, `/fm off`, `/fm` | page audio: mute, unmute, toggle (also `Ctrl+M`) |
| `/fa`, `/fa off`, `/fa status`, `/fa reload` | ad blocker: on/off, statistics, reload the user list |
| `/f ram`, `/f ram off`, `/f ram status` | FRYVO and system RAM; prompt indicator |
| `/fwc study` | create workspace `study` (`/F WORKSPACE CREATE`) |
| `/fwp` | create a private workspace |
| `/fwl`, `/fwu study`, `/fwd study` | list, switch to, close a workspace |
| `/fyl`, `/fyg 3`, `/fyd 3`, `/fyc` | history: list, open #3, delete #3, clear |
| `/fka example.com Example` | add a bookmark (`/F BOOKMARK ADD`) |
| `/fkl`, `/fkg 1`, `/fkd 1`, `/fkc` | bookmarks: list, open #1, delete #1, clear |
| `/fkx marks.json`, `/fki marks.json` | bookmarks: export to a file, import from a file (merge) |
| `/fdl`, `/fdl all` | downloads: last 20, full history |
| `/fes ddg` | select an engine (`/F ENGINE SET`) |
| `/fea name https://…?q={q}` | add a custom engine |
| `/fp` | profile: name, language, sign out of accounts |
| `/fi` | status: workspace, URL, engine, zoom, audio, window state, RAM, ad block |
| `/fv` | FRYVO version |
| `/fh` | full help |
| `/fx` | exit |

Tab completes commands and their arguments (workspaces, engines, history
URLs). Full help with every command form is available via `/fh` inside FRYVO.

## Data storage and privacy

All user data lives outside the project directory, in the home directory,
following the XDG standard (paths can be overridden with `XDG_CONFIG_HOME`,
`XDG_DATA_HOME`, `XDG_STATE_HOME`). The repository contains no history,
cookies or profiles: `git status` stays clean, and `.gitignore` additionally
excludes temporary files, locks and exported bookmarks.

| What | Where |
| --- | --- |
| Settings (workspaces, engines) | `~/.config/fryvo/config.json` |
| User profile (name, language) | `~/.config/fryvo/profile.json` |
| Optional ad blocker list | `~/.config/fryvo/adblock.txt` |
| Browsing history | `~/.local/share/fryvo/profiles/default/history.json` |
| Bookmarks | `~/.local/share/fryvo/profiles/default/bookmarks.json` |
| Downloads list | `~/.local/share/fryvo/profiles/default/downloads.json` |
| Workspace state (page, zoom, audio) | `~/.local/state/fryvo/workspaces.json` |
| Cookies, cache, Qt profile | `~/.local/state/fryvo/profiles/default/` |
| Socket, logs, input history | `~/.local/state/fryvo/` |
| Downloaded files | system downloads folder, usually `~/Downloads` |

On Linux, files containing settings, history, bookmarks, the downloads list
and input history are created with `0600` permissions (owner only), and data
directories with `0700`. The daemon socket and `daemon.log` are also
owner-only. Permissions are set when a file is created; if you changed them
manually or copied directories from another machine, verify them yourself.

Private workspaces do not write history, do not save page state to disk and
are not added to the config. Their cookies and cache live only in memory and
disappear on exit. Files downloaded there remain in the downloads folder
(that is an explicit user action), but they are not added to the shared
`/fdl` list.

## Architecture

```
terminal (fryvo.cli)
  │  CommandParser, SessionManager, HistoryManager, ...
  │  JSON requests over the Unix socket ~/.local/state/fryvo/fryvo.sock
  ▼
daemon (fryvo.browser_manager, PyQt6 + QtWebEngine)
  │  IPCBridge marshals calls onto the Qt main thread
  ▼
SessionWindow windows (one per workspace)
```

- `fryvo/cli.py` — CLI entry point, daemon startup/check, input.
- `fryvo/browser_manager.py` — Qt daemon: windows, profiles, navigation, IPC.
- `fryvo/core/command_parser.py` — command execution.
- `fryvo/core/cmdparse.py` — vim-like line parsing (`/f3b` → `back ×3`).
- `fryvo/core/completion.py` — pure Tab completion (`complete(line, cursor, ctx)`).
- `fryvo/core/inputline.py` — input highlighting, hints and the completion menu (prompt_toolkit).
- `fryvo/core/ipc.py` — Unix socket between the CLI and the daemon.
- `fryvo/core/session_manager.py` — workspaces.
- `fryvo/core/url_detect.py` — URL detection and normalization.
- `fryvo/core/lock.py` — file locks (flock) for the daemon and config.
- `fryvo/core/adblock.py` — ad blocker rules and thread-safe state;
  `memory.py` — `/proc` memory snapshot for the indicator; `render.py` —
  Chromium flags and software/hardware rendering selection.
- `fryvo/core/search_engines.py`, `history_manager.py`, `bookmarks.py`,
  `downloads.py`, `profile.py`, `config.py`, `paths.py`, `colors.py` — search,
  history, bookmarks, downloads, profile, settings, paths, colors.

## Troubleshooting

Check the daemon log: `~/.local/state/fryvo/daemon.log`. On a failed start the
CLI prints the last lines from it. A common cause on hybrid graphics is a
problematic GPU driver; by default `cli.py` starts QtWebEngine with software
rendering. If GPU acceleration is stable on your machine, hardware mode can
be enabled with `FRYVO_GPU=1` (after `/F EXIT` and a fresh start): it removes
`--disable-gpu` and `LIBGL_ALWAYS_SOFTWARE`. If you see artifacts or hangs,
go back to software mode (unset `FRYVO_GPU`).

A stale socket left after a daemon crash can be removed manually:
`rm ~/.local/state/fryvo/fryvo.sock` (the CLI also does this on the next
start).

## Development

```bash
./venv/bin/pip install pytest
./venv/bin/python -m pytest
```

Qt behavior (find in page, zoom, bookmarks, downloads, audio, STOP, hard
reload, ad blocking and memory usage) is additionally verified by offscreen
scripts without a real display:

```bash
QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
  ./venv/bin/python tests/offscreen_find.py
QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
  ./venv/bin/python tests/offscreen_zoom.py
QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
  ./venv/bin/python tests/offscreen_features.py
```

`offscreen_features.py` starts a local HTTP server and verifies the whole
CLI → IPC → window chain: bookmarks (`/fka`, `/fkl`, `/fkg`, `/fkd`, `/fkc`),
their export/import (`/fkx`, `/fki`), a real file download and its appearance
in `/fdl`, audio (`/fm on|off|toggle`, `/fi`), `/ft` on a genuinely slow load,
`/f reload hard` (the server receives a `no-cache` request and serves a new
page version), and that the number of windows/`QtWebEngineProcess` processes
does not grow while daemon RSS stays within a few MiB. `offscreen_zoom.py`
additionally checks that workspace zoom and mute state are written to
`workspaces.json` and restored from disk by a new window.

GPL v3 license headers are added by the `add_license_header.py` script.

## License

Copyright (C) 2026 FRYVONYX

FRYVO-BROWSER is free software licensed under the
GNU General Public License v3.0. Any derivative work must keep the
same license and preserve the original author's copyright notice.
See the [LICENSE](LICENSE) file.
