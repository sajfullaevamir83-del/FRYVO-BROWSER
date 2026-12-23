# FRYVO Browser — Terminal Edition

**Version 1.8.2** · [Русская версия](README.md)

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

Project repository: **https://github.com/sajfullaevamir83-del/FRYVO-BROWSER**

## Contents

- [Features](#features)
- [Requirements and compatibility](#requirements-and-compatibility)
- [Installing from scratch](#installing-from-scratch)
- [First launch and smoke test](#first-launch-and-smoke-test)
- [Updating and uninstalling](#updating-and-uninstalling)
- [Quick start](#quick-start)
- [Command syntax](#command-syntax)
- [Command reference](#command-reference)
- [Where data lives and how privacy is protected](#where-data-lives-and-how-privacy-is-protected)
- [Architecture](#architecture)
- [RAM, performance and rendering](#ram-performance-and-rendering)
- [Environment variables](#environment-variables)
- [Troubleshooting](#troubleshooting)
- [Development and tests](#development-and-tests)
- [License and contacts](#license-and-contacts)

## Features

- **Workspaces** — named browser windows with their own page and history; a
  shared profile (cookies and logins work across all normal workspaces), with
  the active workspace shown in the prompt. Closing a window does not delete the
  workspace: it stays in `/fwl` asleep — its page is discarded
  (`LifecycleState.Discarded`), not rendered and holding no renderer memory;
  `/fwu <name>` wakes it. `/fws <name>` (`/f workspace sleep`) explicitly closes
  the window while keeping the workspace; `/fwd <name>` deletes a workspace only
  after confirmation. A created but never-opened workspace gets a window only
  on first use/go.
- **Private workspaces** — separate cookies, no history, everything is wiped
  when FRYVO stops; closing a private workspace window (or `/fwd`) immediately
  wipes its cookies/cache and releases the profile (the name stays in the
  current CLI, and reopening starts a clean session). `/fws` on a private
  workspace closes its window but keeps the session in memory until the daemon
  stops. A file downloaded in a private workspace is saved to the downloads
  folder but is not added to the shared `/fdl` list; private page URLs are not
  written to history or regular `daemon.log` messages.
- **Search** — built-in engines (google, duckduckgo, bing, yandex), short
  aliases (`ddg`, `g`, `b`, `y`), custom engines via `/F ENGINE ADD` (built-ins
  can be overridden too), removing engines (including built-ins), and `/FS`
  search mode. Alias names are reserved.
- **History** — per normal workspace: list, go to an entry, delete an entry,
  clear, and search URLs (`/f history find`).
- **Bookmarks** — one shared numbered list in `bookmarks.json` for all
  workspaces: add with a title, list, open, rename (`/f bookmark rename`),
  delete, clear, plus JSON export and import (`/fkx`, `/fki`) for moving
  bookmarks to another machine. They are stored and read only by the CLI; the
  daemon and QtWebEngine know nothing about them, so browser RAM usage is
  unaffected.
- **Protection against accidental deletion** — deleting a workspace, signing
  out of the profile, clearing history/bookmarks, deleting a bookmark, a vault
  entry or a search engine requires explicit `y/yes/да` confirmation (default
  `N`; `n`, Enter, EOF or Ctrl+C cancels).
- **Password vault** — local encrypted safe for passwords: `scrypt` derives
  the key from the master password and `AES-256-GCM` encrypts the whole file
  (even site names and logins). The master password and entry passwords are
  typed hidden and never enter CLI history; the master password is not stored
  anywhere. The vault lives in the CLI process and supports idle auto-lock, a
  password generator, encrypted export/import, clipboard copy and form
  autofill (`/f vault fill`); the daemon receives the login/password over the
  local socket only for the fill request and does not store them.
- **Privacy and anti-tracking** — third-party cookies are blocked, requests
  carry `DNT: 1` and `Sec-GPC: 1`, cross-origin `Referer` is reduced to the
  origin (and removed in private windows), hyperlink-auditing pings are
  blocked, Privacy Sandbox and Chromium telemetry features are disabled, and
  WebRTC does not expose local IPs. None of this adds processes or noticeable
  RAM use.
- **Downloads** — `/fdl` lists every downloaded file: state marker (✓ done,
  ⚠ interrupted, ✗ cancelled), time, size on disk and source URL; `/fdl all`
  shows the full list. The daemon maintains `downloads.json`, so the list is
  visible from any workspace. Files are saved to the system downloads folder
  and existing files are never overwritten. Active downloads can be cancelled
  (`/fdl cancel`), files or their folder opened (`/fdl open`) and source URLs
  retried (`/fdl retry`).
- **Site permissions** — camera, microphone, geolocation, notifications and
  other site requests are denied by default; `/f perm allow|deny <origin>
  <feature>` allows or denies a specific origin. Normal permissions persist in
  `permissions.json`, private ones live in memory only.
- **Site data management** — `/f clear cache` clears the HTTP cache,
  `/f clear cookies [origin]` clears cookies (all or one open origin),
  `/f clear site <origin>` clears cookies and local storage of a site,
  `/f clear all` clears everything, separately from signing out everywhere.
- **Profile** — name and page language (`Accept-Language`), sign out of all
  accounts. Changing the language applies immediately without a restart: the
  shared profile and all private profiles are updated and open pages are
  reloaded.
- **Vim-like command language** — chains of short commands, numeric repeats,
  history-based input completion, and input/help highlighting.
- **Tab completion** — commands and groups (`/fg`, `/fes`, …), full words,
  workspace names (including private ones), engines and their aliases, URLs
  from the current workspace history (newest first), and bookmark numbers.
  The menu opens only on Tab, with no hints while typing.
- **Find in page** — `/F FIND <text>` (`/fn <text>`), `next`/`prev`/`clear`;
  the CLI prints `Match N of M` or `Not found`.
- **Zoom** — `/F ZOOM IN|OUT|RESET|<N>` (`/fz …`) and `Ctrl++`, `Ctrl+-`,
  `Ctrl+0`; step ×1.1, limits 25–500%. Current zoom is shown in `/fi`. Each
  workspace's zoom is saved to disk and restored on the next launch.
- **Page audio** — `/F MUTE [ON|OFF|TOGGLE]` and `Ctrl+M`: mute is a flag
  (`audioMuted`) on the existing page, creating no new objects or processes;
  `/fi` shows `Audio: muted`. Mute state also survives a daemon restart.
- **Ad blocker** — `/F ADBLOCK [ON|OFF|STATUS|RELOAD]` (`/fa`), enabled by
  default. The daemon intercepts QtWebEngine network requests and blocks known
  ad/tracker domains, ad paths (`/ads/`, `pagead`, etc.) and scripts before
  they are downloaded, so banners cost no RAM or traffic. The built-in list is
  complemented by the optional `~/.config/fryvo/adblock.txt` with one domain or
  `/path/` per line, including `@@domain` and `@@/path/` exceptions.
  Lightweight subscriptions (`/fa sub …`) are downloaded by the CLI into a
  local cache and support domains, hosts lines, `||domain^`, paths and `@@`
  exceptions. The setting is stored in `config.json` and works in private
  workspaces. Top-level navigation to a page is never blocked.
- **RAM indicator** — `RAM 312M` after the workspace name in the prompt;
  `/F RAM [ON|OFF|STATUS]` (`/f memory`) shows combined memory usage (PSS,
  shared pages counted once; RSS is the fallback) of the daemon and
  `QtWebEngineProcess` processes, free system memory, and toggles the
  indicator. Indicator color: green, yellow below 20% free, red below 10%.
  `/fi` also shows RAM.
- **Stop and hard reload** — `/F STOP` (`/ft`) stops loading the current page;
  `/F RELOAD HARD`, `/F HARDRELOAD` (`/fu`) and `Ctrl+Shift+R` reload bypassing
  the cache. These use the existing page's standard `WebAction`s — no new
  windows or renderer processes are created.
- **Keyboard navigation** — `F5`/`Ctrl+R` reload the page, `Alt+Left`/
  `Alt+Right` move back/forward in history.
- **Fullscreen** — F11 and page player fullscreen buttons.
- **Low RAM footprint** — one renderer process for all workspaces, GPU/WebGL
  disabled by default, Chromium spellcheck and background services disabled;
  a hidden or closed window discards its page (`LifecycleState.Discarded`) and
  restores it when shown. `Ctrl+C` exits only the terminal; the daemon keeps
  running, and `/F EXIT` closes everything.
- **Low-RAM mode for weak machines** — enabled automatically at `<= 1.5 GB`
  RAM or with `/f lowram on`. A hidden window fully destroys its
  `QWebEnginePage` after 2 seconds (the renderer process exits too) and
  recreates it from the saved URL on wake; a watchdog unloads sleeping
  workspaces when free RAM drops below 10%. JS heap is capped at 384 MB,
  caches are reduced, bfcache/prefetch/spare renderer are disabled.
- **Lightweight YouTube** — `/f play [audio|480|720|1080] <url>` starts `mpv`
  + `yt-dlp` as a separate process (480p H.264/AVC by default) instead of a
  Chromium page costing hundreds of megabytes.

## Requirements and compatibility

### Supported systems

- **Linux with a graphical session** (X11 or Wayland) — the officially
  supported platform. The daemon talks to the CLI through a Unix socket
  (`~/.local/state/fryvo/fryvo.sock`).
- **Python 3.10+** with the `venv` module (on Debian/Ubuntu this comes from
  the `python3-venv` package).
- **Qt/Chromium system libraries**: X11/XCB, OpenGL/EGL, fontconfig,
  NSS/NSPR, D-Bus, ALSA (see distro commands below).
- **Python dependencies** (installed automatically from `requirements.txt`):
  - `PyQt6>=6.6`
  - `PyQt6-WebEngine>=6.6`
  - `prompt_toolkit>=3.0`
  - `cryptography>=42` (vault encryption: AES-256-GCM)

FRYVO targets Linux and works on distributions and architectures for which
`PyQt6-WebEngine` wheels exist (x86_64, aarch64, etc.). No compilation is
needed: Python, venv and the Qt/Chromium system libraries are enough. The
first launch requires internet access to download PyQt6/PyQt6-WebEngine
(large packages, usually several hundred megabytes).

**Windows and macOS are not officially supported.** The code uses a Unix
socket, a bash launcher `run.sh`, and XDG paths; on Windows this would require
rewriting the IPC and installer. On macOS the Unix part is theoretically
compatible, but the project has not been tested there.

**Data is not synchronized automatically between devices.** Settings, history
and profiles are stored locally on each machine. Use bookmark export/import
(`/fkx marks.json` and `/fki marks.json`) to move bookmarks; the file can be
copied to another device by any means. History and settings can be moved
manually by copying the directories from the table below.

### Checking the environment before installing

```bash
python3 --version                  # 3.10 or newer is required
python3 -m venv --help >/dev/null  # the venv module must be available
echo "Session: ${XDG_SESSION_TYPE:-unknown}"
echo "DISPLAY=$DISPLAY WAYLAND_DISPLAY=$WAYLAND_DISPLAY"
```

If `python3 -m venv` reports `No module named venv` or
`ensurepip is not available`, install `python3-venv` (Debian/Ubuntu) or
`python3`/`python3-pip` (other distributions) — see the commands below.

## Installing from scratch

### Step 1. Download the project

Choose one of two equivalent options: `git clone` (requires installed `git`;
convenient for updates via `git pull`) or the ZIP archive (no Git required).
FRYVO itself does not need Git to run.

#### Option A — with `git clone`

If Git is already installed:

```bash
git clone https://github.com/sajfullaevamir83-del/FRYVO-BROWSER.git
cd FRYVO-BROWSER
```

If Git is not installed yet and you want to use this option:

```bash
# Debian/Ubuntu
sudo apt update && sudo apt install -y git
# Fedora
sudo dnf install -y git
# Arch/Manjaro
sudo pacman -S --needed git
```

Verify the download:

```bash
ls -la
# you should see: run.sh, requirements.txt, pyproject.toml, fryvo/, tests/, README.md
```

#### Option B — ZIP archive (no Git needed)

Download the `main` branch archive from GitHub:

```bash
curl -L -o FRYVO-BROWSER-main.zip \
  https://github.com/sajfullaevamir83-del/FRYVO-BROWSER/archive/refs/heads/main.zip
unzip FRYVO-BROWSER-main.zip
cd FRYVO-BROWSER-main
```

Alternatively open https://github.com/sajfullaevamir83-del/FRYVO-BROWSER in a
browser, click the green **Code → Download ZIP** button and unpack the archive
manually. After unpacking, the directory is named `FRYVO-BROWSER-main` (or
whatever you renamed it to).

If `curl` or `unzip` is missing:

```bash
# Debian/Ubuntu
sudo apt update && sudo apt install -y curl unzip
# Fedora
sudo dnf install -y curl unzip
# Arch/Manjaro
sudo pacman -S --needed curl unzip
```

> A ZIP archive may not preserve the executable bit on `run.sh`. If you get
> `Permission denied`, run `chmod +x run.sh` or invoke it as `bash run.sh`.

### Step 2. Install system packages

Python dependencies are installed automatically, but QtWebEngine still needs
a set of system libraries. Typical commands are below; exact package names
can vary slightly between distribution releases.

#### Ubuntu / Debian / Linux Mint

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip

sudo apt install -y \
  libgl1 libegl1 libfontconfig1 libdbus-1-3 libnss3 libnspr4 \
  libxkbcommon0 libxkbcommon-x11-0 \
  libx11-xcb1 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
  libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-shm0 \
  libxcb-sync1 libxcb-xfixes0 libxcb-xinerama0 libxcb-xkb1 \
  libxcb-glx0 libxcb-dri3-0 libxcb-present0 libxshmfence1 \
  libxcomposite1 libxdamage1 libxfixes3 libxi6 libxrandr2 libxrender1 \
  libxtst6 libxcursor1 libasound2
```

On Ubuntu 24.04+ the ALSA package may be named `libasound2t64`. If `apt`
reports that `libasound2` cannot be found, replace it with `libasound2t64`
(or install `sudo apt install -y libasound2t64`). For Wayland sessions,
`libwayland-client0` and `libwayland-egl1` are usually installed already; if
no window appears, make sure they are present.

#### Fedora

```bash
sudo dnf install -y python3 python3-pip python3-virtualenv

sudo dnf install -y \
  mesa-libGL mesa-libEGL fontconfig dbus-libs nss nspr alsa-lib \
  libxkbcommon libxkbcommon-x11 \
  xcb-util xcb-util-cursor xcb-util-image xcb-util-keysyms \
  xcb-util-renderutil xcb-util-wm \
  libXcomposite libXdamage libXfixes libXi libXrandr libXrender \
  libXtst libXcursor
```

#### Arch / Manjaro

```bash
sudo pacman -S --needed python python-pip

sudo pacman -S --needed \
  mesa fontconfig dbus nss nspr alsa-lib \
  libxkbcommon libxkbcommon-x11 \
  xcb-util xcb-util-cursor xcb-util-image xcb-util-keysyms \
  xcb-util-renderutil xcb-util-wm \
  libxcomposite libxdamage libxfixes libxi libxrandr libxrender \
  libxtst libxcursor
```

#### Other distributions

You need the same library groups: `python3` with `venv`,
`mesa-libGL`/`libgl1`, `libEGL`, `fontconfig`, `dbus`, `nss`/`nspr`,
`libxkbcommon` (+ X11), `xcb-util-*`, X11 libraries (`libXcomposite`,
`libXdamage`, `libXfixes`, `libXi`, `libXrandr`, `libXrender`, `libXtst`,
`libXcursor`), and `alsa-lib`. On openSUSE, for example:

```bash
sudo zypper install -y python3 python3-pip python3-virtualenv \
  libGL1 libEGL1 fontconfig libdbus-1-3 mozilla-nss mozilla-nspr alsa-lib \
  libxkbcommon0 libxkbcommon-x11-0 xcb-util-cursor xcb-util-image \
  xcb-util-keysyms xcb-util-renderutil xcb-util-wm \
  libXcomposite1 libXdamage1 libXfixes3 libXi6 libXrandr2 libXrender1 \
  libXtst6 libXcursor1
```

If Qt complains that the `xcb` platform plugin failed to load, find missing
libraries using the command in the
[Troubleshooting](#troubleshooting) section.

### Step 3. Run `run.sh`

From the project directory:

```bash
cd FRYVO-BROWSER     # or cd FRYVO-BROWSER-main for the ZIP archive
./run.sh
```

If the executable bit was lost:

```bash
chmod +x run.sh
./run.sh
```

What `run.sh` does on first launch:

1. Creates a virtual environment `venv/` inside the project directory (if it
   does not exist): `python3 -m venv venv`.
2. Activates `venv/`.
3. Checks whether `PyQt6.QtWebEngineWidgets`, `prompt_toolkit` and `cryptography` can be
   imported. If not, installs `requirements.txt` via
   `pip install -r requirements.txt`.
4. Runs `python3 -m fryvo.cli` with `PYTHONPATH` pointing at the project
   directory.

On later launches installation is skipped if dependencies are present. The
script can be run from any directory by absolute or relative path:

```bash
bash /path/to/FRYVO-BROWSER/run.sh
```

`run.sh` changes its working directory to its own folder, and user data still
lives in XDG directories, not next to the script.

On launch you will see the banner, a `Session: main` line, and a prompt like:

```
fryvo[main] RAM 34.1M>
```

The `RAM` indicator may be absent if the daemon has not started yet or the
indicator was disabled with `/f ram off`.

### Manual installation (without `run.sh`)

If you prefer to manage the environment yourself:

```bash
cd FRYVO-BROWSER
python3 -m venv venv          # needs python3-venv on Debian/Ubuntu
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
PYTHONPATH="$PWD" python -m fryvo.cli
```

Later, from this directory:

```bash
source venv/bin/activate
PYTHONPATH="$PWD" python -m fryvo.cli
```

Or install the project as a package into the same environment (provides the
`fryvo` command):

```bash
pip install .
fryvo
```

For development, an editable install is convenient:

```bash
pip install -e ".[dev]"
fryvo
```

> If you run the daemon/CLI manually, remember that `run.sh` sets
> `PYTHONPATH` automatically; it is also needed when running
> `python -m fryvo.cli` without installing the package.

### First launch and smoke test

1. At the FRYVO prompt run:

   ```
   /fv
   /fi
   /fg example.com
   /fwl
   ```

   `/fv` prints the version (`FRYVO Browser v1.0.0`), `/fg example.com`
   opens the browser window, `/fi` shows the active workspace status, and
   `/fwl` lists workspaces.

2. Return to the terminal (the browser window may take focus — this is
   normal) and close everything:

   ```
   /fx
   ```

   This closes all windows and stops the daemon. `Ctrl+C` in the terminal
   exits only the CLI; the daemon and open pages keep running until `/fx`.

3. If something did not open, check the log:

   ```bash
   tail -n 50 ~/.local/state/fryvo/daemon.log
   ```

### Updating and uninstalling

#### Updating

If the project was cloned with Git (option A):

```bash
# First stop the old daemon inside FRYVO:
#   /f exit
cd FRYVO-BROWSER
git pull --ff-only origin main
./run.sh
```

If you used the ZIP archive (option B), download the fresh archive from the link above
and unpack it into a new directory (or replace project files except `venv/`
and user data — user data lives outside the project). Then run `./run.sh`: it
checks dependencies and installs any new ones.

After updating the code, **you must restart the daemon**: the old
`fryvo.browser_manager` process keeps running the previously loaded code until
stopped via `/f exit`. `/f exit` closes all windows and terminates the daemon;
the next `./run.sh` starts the updated version.

#### Uninstalling

1. Exit FRYVO with `/f exit` (or terminate the daemon if the CLI is already
   closed).
2. Remove the project directory including `venv/`:

   ```bash
   rm -rf /path/to/FRYVO-BROWSER
   ```

3. To also delete all user data (settings, history, bookmarks, cookies, cache,
   logs):

   ```bash
   rm -rf ~/.config/fryvo ~/.local/share/fryvo ~/.local/state/fryvo
   ```

   **Warning:** this irreversibly deletes history, bookmarks, settings, the
   password vault and profiles. Downloaded files in the downloads folder (`~/Downloads` or a
   localized XDG folder) are not removed — delete them separately if needed.

## Quick start

| Command | What it does |
| --- | --- |
| `example.com` | open an address (URL is auto-detected; plain text is not searched — use `/fs`) |
| `/fg example.com` | go to an address (`/F GO`) |
| `/fs query` | search with the current engine; `/fs` without a query enters search mode |
| `/fb`, `/ff`, `/fr` | back, forward, reload (also `Alt+Left`, `Alt+Right`, `F5`/`Ctrl+R`) |
| `/ft`, `/fu`, `/f reload hard` | stop loading; reload bypassing cache (also `Ctrl+Shift+R`) |
| `/fbb`, `/f3b`, `/fbr` | chains: back twice, back 3 times, back then reload |
| `/fn text`, `/f find text` | find text on the page |
| `/fn next`, `/fn prev`, `/fn clear` | next/previous match, clear highlighting |
| `/fz in`, `/fz out`, `/fz reset`, `/fz 150` | page zoom (25–500%); also `Ctrl++`, `Ctrl+-`, `Ctrl+0` |
| `/fm on`, `/fm off`, `/fm` | page audio: mute, unmute, toggle (also `Ctrl+M`) |
| `/fa`, `/fa off`, `/fa status`, `/fa reload` | ad blocker: on/off, statistics, reload user list and subscriptions |
| `/fa sub list`, `/fa sub add <url\|file> [name]`, `/fa sub update [name]`, `/fa sub del <name>` | lightweight adblock subscriptions: list, add/update, remove |
| `/f ram`, `/f ram off`, `/f ram status` | FRYVO and system RAM; prompt indicator |
| `/f lowram on`, `/f lowram off`, `/f lowram auto`, `/f lowram status` | low-RAM mode for weak machines (1 GB RAM) |
| `/f play 480 youtube.com/watch?v=…` | play YouTube in external mpv (480p by default) |
| `/fwc study` | create workspace `study` (`/F WORKSPACE CREATE`) |
| `/fwp` | create a private workspace |
| `/fwl`, `/fwu study`, `/fws study`, `/fwd study` | list, switch/wake, close window without deleting, delete workspace (with confirmation) |
| `/fyl`, `/fyg 3`, `/fyd 3`, `/fyc` | history: list, open #3, delete #3, clear |
| `/fka example.com Example` | add a bookmark (`/F BOOKMARK ADD`) |
| `/fkl`, `/fkg 1`, `/fkd 1`, `/fkc` | bookmarks: list, open #1, delete #1, clear |
| `/fkx marks.json`, `/fki marks.json` | bookmarks: export to file, import from file (merge) |
| `/f vault init` | create the encrypted password vault |
| `/f vault add site login` | add a password (typed hidden) |
| `/f vault list`, `/f vault get site`, `/f vault copy site` | list, show password, copy to clipboard |
| `/f vault lock`, `/f vault passwd` | lock the vault, change master password |
| `/f vault gen 24` | generate a strong password |
| `/f vault export backup.json`, `/f vault import backup.json` | encrypted backup and merge |
| `/fdl`, `/fdl all` | downloaded files: latest 20, full history |
| `/fes ddg` | choose engine (`/F ENGINE SET`) |
| `/fea name https://…?q={q}` | add a custom engine |
| `/fp` | profile: name, language, sign out (with confirmation) |
| `/fi` | status: workspace, URL, engine, zoom, audio, window state, RAM, ad blocker |
| `/fv` | FRYVO version |
| `/fh` | full help |
| `/fx` | exit (close windows and stop the daemon) |

> Do not confuse `/fm` (mute, audio) with `/f memory` (full word, memory).
> `/f ram` is the short way to show memory.

Tab completes commands and their arguments (workspaces, engines, history URLs,
bookmark numbers). Full help for all command forms is available as `/fh` inside
FRYVO.

## Command syntax

### Prefix and case

Every command starts with `/f` or `/fryvo` (case-insensitive: `/F` and
`/Fryvo` work too). The space after `/f` is optional: `/f go example.com`,
`/fg example.com` and `/F GO example.com` are the same command. Groups accept
both short letters and full words:

```
/fwc study          /f workspace create study     /F WORKSPACE CREATE study
/fes ddg            /f engine set ddg
/fka example.com    /f bookmark add example.com
/fyg 2              /f history go 2
```

### Chains and repeats

Commands without arguments can be chained and repeated numerically:

```
/fb       back
/fbb      back twice
/f3b      back 3 times
/f10b     back 10 times
/fbr      back, then reload
/f2bg example.com   back twice, then go to the address
```

Rules:

- A command with an argument (`<...>`) must be the last one in a chain.
- Repeat count is 1..1000; repeating a command with an argument is rejected.
- An unknown letter or extra argument produces a clear error and the command
  is not executed.

### Addresses and plain text

- A URL-like string (`example.com`, `localhost:8080`, `192.168.1.1`,
  `https://…`, `file://…`, `about:blank`) opens directly.
- Plain text is **not** searched automatically: FRYVO suggests `/fs <query>`.
  This prevents accidental searches from address typos.
- A string starting with `/` that is not a valid FRYVO command produces
  `Invalid command prefix` with a hint.

### Search mode

- `/fs` with no argument enters search mode: the prompt changes to
  `search[workspace|engine]>`.
- In this mode any line not starting with `/` is sent to the current search
  engine.
- `/f` commands still work (`/fb`, `/fes ddg`, `/fg site.com`).
- To leave search mode, type a bare `/f` (or `/fryvo`); exiting FRYVO of
  course ends it too.
- `/fs query` and `/f search query` perform a one-off search without entering
  search mode.

### Tab completion and input

- Tab opens the completion menu (no automatic hints while typing): commands,
  subcommands, workspace names, engines and aliases, URLs from the current
  workspace history, bookmark numbers, and suitable arguments
  (`on/off/status`, `hard`, `all`, etc.).
- Left/right arrows, Backspace/Delete and command history work through
  `prompt_toolkit` (if installed and output is a terminal) or `readline` in
  plain mode.
- Entered commands are saved to input history
  `~/.local/state/fryvo/history_input` (prompt_toolkit) or
  `~/.local/state/fryvo/history` (readline). Only the owner can access both
  files.
- Colors are enabled only when writing to a real terminal and are disabled by
  `NO_COLOR=1` or `FRYVO_COLOR=0`.

## Command reference

Full help is always available inside FRYVO via `/fh` (`/f help`).

### Navigation

| Command | Aliases | Description |
| --- | --- | --- |
| `/f go <url>` | `/fg`, `/fo`, `/f open` | open a URL in the active workspace |
| `/f search <query>` | `/fs` | search with the current engine, or enter search mode without a query |
| `/f back` | `/fb` | back in page history |
| `/f forward` | `/ff` | forward in page history |
| `/f reload` | `/fr` | reload the page |
| `/f reload hard` | `/fu`, `/f hardreload` | reload bypassing HTTP cache (`Ctrl+Shift+R`) |
| `/f stop` | `/ft` | stop loading the page |

- Back/Forward do not create duplicate history entries; failed loads are not
  recorded either.
- `/f go`/`/fg` opens the page in the active workspace; if its window does not
  exist yet, it is created lazily.
- Hard reload and stop use the existing page's standard `WebAction`s; no new
  windows or renderer processes are created.

### Find in page

| Command | Description |
| --- | --- |
| `/fn <text>` (`/f find <text>`) | find text, jump to the first match; prints `Match N of M` or `Not found` |
| `/fn next` | next match |
| `/fn prev` | previous match |
| `/fn clear` | remove highlighting and forget the query |

Search uses QtWebEngine's `findText` on the current page. The query stays in
window memory until `clear` or a new navigation (`/fg`).

### Zoom

| Command | Description |
| --- | --- |
| `/fz in` | zoom in by ×1.1 |
| `/fz out` | zoom out by ÷1.1 |
| `/fz reset` | reset to 100% |
| `/fz 150` or `/fz 150%` | set the given percentage; valid range 25–500% (out-of-range values are clamped) |

`Ctrl++`, `Ctrl+=`, `Ctrl+-`, `Ctrl+0` also work in the browser window. Each
normal workspace's zoom is saved to `~/.local/state/fryvo/workspaces.json` and
restored on the next launch. `/fi` shows the current value.

### Page audio

| Command | Description |
| --- | --- |
| `/fm` or `/fm toggle` | toggle audio |
| `/fm on` | mute the page |
| `/fm off` | unmute the page |

`Ctrl+M` also works. Synonyms `true/false`, `mute/unmute`, `1/0` are accepted.
Mute state lives on the existing page (`audioMuted`) and is persisted for
normal workspaces across restarts. For a workspace that is not open yet the
command returns `No open window for workspace '…'`.

### User profile

| Command | Description |
| --- | --- |
| `/fp` (`/f profile`) | show the profile card: name, language, engine |
| `/fp set name <name>` | change the name (up to 32 characters, whitespace normalized) |
| `/fp set lang <code>` | page language: `ru`, `en`, `ky`, `kk`, `uk`, `de`, `fr`, `es`, `tr`, `ru-RU`, etc.; `auto`/`default`/`off` = system default |
| `/fp logout` | sign out of all accounts in the shared profile (asks for confirmation) |

`set lang` immediately updates `Accept-Language` on the shared profile and all
open private profiles and reloads open `http/https` pages — no restart needed.
Language codes are normalized (`ru_ru` → `ru-RU`). Before logout the CLI shows
a warning and requires `y/yes/да`; if confirmed it clears cookies, HTTP cache,
visited links, `localStorage`/`sessionStorage`, IndexedDB, Service Worker and
other local storage of the shared profile. The user profile (name/language) is
stored in `~/.config/fryvo/profile.json`.

### Site permissions

| Command | Description |
| --- | --- |
| `/f perm` (`/f perm list`) | show saved permissions |
| `/f perm allow <origin> <feature>` | allow a feature for an origin |
| `/f perm deny <origin> <feature>` | explicitly deny a feature |
| `/f perm clear [origin]` | forget all permissions or one origin's permissions |

Features: `media-audio` (microphone), `media-video` (camera),
`media-audio-video`, `geolocation`, `notifications`, `clipboard`,
`mouse-lock`, `local-fonts`, `desktop-video`, `desktop-audio`,
`desktop-audio-video`. Every request is denied by default — camera and
microphone stay off until explicitly allowed. Origins are normalized to
`scheme://host[:port]`, so the path and query do not matter. Normal workspace
permissions are stored in `~/.config/fryvo/permissions.json` (0600); private
workspaces keep them in memory only and forget them on close. Example:
`/f perm allow https://meet.example media-audio-video`.

### Site data

| Command | Description |
| --- | --- |
| `/f clear cache` | clear the HTTP cache of the shared and open private profiles |
| `/f clear cookies` | delete all cookies (asks for confirmation) |
| `/f clear cookies <origin>` | delete non-HttpOnly cookies of one origin in its open pages |
| `/f clear site <origin>` | delete cookies and local storage of an origin (confirmation) |
| `/f clear all` | clear cache, cookies and local storage of all sites (confirmation) |

`clear cache` and `clear cookies` without an origin use QtWebEngine profile
APIs. Per-origin clearing runs JavaScript in open pages of that origin and
removes `document.cookie`, `localStorage`, `sessionStorage`, Cache Storage and
IndexedDB; reload the page afterwards. HttpOnly cookies of one site are not
reachable from JavaScript — use `/f clear cookies` (all sites) or
`/f profile logout` for those.

### Ad blocker

| Command | Description |
| --- | --- |
| `/fa` or `/fa status` | show state, blocked requests since daemon start, and rule count |
| `/fa on` | enable blocking (saved in `config.json`) |
| `/fa off` | disable blocking (saved in `config.json`) |
| `/fa reload` | re-read the user rules file and subscriptions without restarting |
| `/fa sub list` | show subscriptions, rule counts and update dates |
| `/fa sub add <url\|file> [name]` | fetch/copy a subscription into the local cache and add it |
| `/fa sub update [name]` | refresh one or all subscriptions; on failure the old cache stays |
| `/fa sub del <name>` | remove a subscription and its cache file |
| `/fa sub l\|a\|u\|d …` | short aliases for list/add/update/del |

- Enabled by default; works in private workspaces too.
- The built-in list covers popular ad/tracker domains, ad path segments
  (`/ads/`, `pagead`, `adserver`, …), typical ad scripts and query parameters.
- Optional file `~/.config/fryvo/adblock.txt`: one entry per line — a domain
  (`ads.example.com`) or a path fragment (`/ads/`). Blank lines and lines
  starting with `#` or `!` are ignored. Hosts format (`0.0.0.0 domain`) and
  `||domain^` entries are supported. User rules are **added** to the built-in
  list; built-in rules can only be disabled entirely via `/fa off`.
  `@@domain` and `@@/path/` lines are exceptions: they take precedence over
  all blocking rules, including built-in ones.
- **Lightweight subscriptions**: `/fa sub add <url|file> [name]` accepts an
  http(s) URL or a local file up to 2 MiB. The CLI stores the text in
  `~/.config/fryvo/adblock_subs/<name>.txt` and maintains the
  `adblock_subscriptions.json` registry; the daemon never uses the network and
  reads only local files. Supported syntax: domains, hosts lines,
  `||domain^`, path fragments, `@@` exceptions and `$` options (options are
  dropped); cosmetic `##` rules are ignored. `/fa sub update` refreshes the
  cache and a failed update keeps the previous rules.
- Main-frame navigation is never blocked so you can always open a site
  manually.
- URL match results are cached in a bounded LRU cache (512 entries): repeated
  requests for the same URL do not re-parse it or re-scan the rules, while the
  counter still counts every request. `/fa reload` clears the cache.
- The blocked counter lives in daemon memory, resets on daemon restart and is
  not persisted.

### Workspaces

Workspaces are named browser windows with their own page and their own
history. Normal workspaces share one profile (shared cookies and logins);
private workspaces are isolated.

| Command | Description |
| --- | --- |
| `/fwc <name> [PRIVATE]` (`/f workspace create`) | create a workspace; normal without `PRIVATE`, private with `PRIVATE` |
| `/fwp [name]` (`/f workspace private`) | create a private workspace; without a name, `private1`, `private2`, … are chosen automatically |
| `/fwl` (`/f workspace list`) | list workspaces |
| `/fwu <name>` (`/f workspace use`) | switch to a workspace, show/wake its window |
| `/fws <name>` (`/f workspace sleep`) | close the workspace window without deleting it: it stays in the list and config |
| `/fwd <name>` (`/f workspace close`) | delete a workspace and its saved state (the active one can be deleted too; asks for confirmation) |

Workspace names: Latin letters, digits, `-` and `_` (`study`, `work-2`).
Spaces and non-ASCII letters are not allowed. The old `/f session …` command
name remains as a synonym of `/f workspace …`.

How it works:

- **Lazy creation.** `/fwc` and `/fwp` only register the workspace in config
  and CLI memory. The Qt window and `QWebEnginePage` are created on first
  `/fwu`, `/fg`, or another action that needs a window. A created but unopened
  workspace therefore holds no renderer memory.
- **Sleeping workspaces.** Closing a normal workspace window with the close
  button or `/fws <name>` (`/f workspace sleep`) does not remove the workspace:
  its page switches to `LifecycleState.Discarded` (in low-RAM mode it is fully
  destroyed after 2 seconds), the window hides, and the renderer frees memory.
  `/fwl` keeps showing it with `(sleeping)`, `/fi` shows
  `Window: sleeping (page discarded)`, and `/fwu <name>` wakes the page. The
  last URL, zoom and mute state are restored on the next launch. `/fwd <name>`
  (`/f workspace close`) is deletion: it asks for confirmation and removes the
  saved state. Sleeping the active workspace with `/fws` switches the CLI to
  another workspace if one exists, but the slept workspace stays.
- **Deleting the active workspace.** `/fwd` automatically switches the CLI to
  another workspace (preferring the last normal one). The last normal workspace
  cannot disappear: if you delete it, an empty `main` is recreated in its place.
- **Private workspaces.** Each private workspace has its own
  `QWebEngineProfile` with no name and no disk paths: cookies and cache live
  only in memory. Private workspaces keep no history, do not persist URL/zoom/
  mute, are not written to `config.json`, and do not show up in history
  completion. The prompt marks them `fryvo[private:name]>`. Closing a private
  workspace window (window close button or `/fwd`) immediately deletes the
  window, page, and profile — cookies/cache are wiped; the name remains in the
  current CLI and reopening starts a clean profile. `/fws <name>`
  (`/f workspace sleep`) on a private workspace only hides the window and keeps
  the session in memory until the daemon stops. After the daemon stops (`/fx`),
  private workspaces disappear completely. A closed private profile leaves no
  traces on disk; a downloaded file is saved to the downloads folder but not
  added to `/fdl`.
- **Shared profile.** Normal workspaces share cookies, logins and cache in
  `~/.local/state/fryvo/profiles/default/`, but have separate pages, browser
  history and saved window state. The shared profile is never private.

### History

History is kept per normal workspace; private workspaces keep none.

| Command | Description |
| --- | --- |
| `/fyl [all]` (`/f history list`) | latest 20 entries of the current workspace; `all` — full history of all workspaces without limits |
| `/fyg <number>` (`/f history go`) | open an entry by number (does not duplicate it in history) |
| `/fyd <number> [workspace]` (`/f history del`) | delete an entry; workspace can be given for a closed/different workspace |
| `/fyc [name\|all]` (`/f history clear`) | clear history of the current workspace, a named workspace, or all (`all`) |
| `/fyf [--all] <text>` (`/f history find`) | find entries whose URL contains the text (case-insensitive); `--all` searches all workspaces |

Search prints matches newest first with their original numbers, so a match can
be opened with `/fyg <number>` or deleted with `/fyd <number>`. With `--all`
the workspace name is shown before the number.

Numbering starts at 1; entries are listed oldest first (newest at the bottom).
Up to 500 entries per workspace are kept; oldest are dropped when full. Only
successful `http/https` loads are recorded, including in-page link navigation
(SPA navigations are covered too), but not Back/Forward or failed loads.
Consecutive identical URLs are not duplicated. History file:
`~/.local/share/fryvo/profiles/default/history.json`. `/fyd` and `/fyc` ask for
`y/N` confirmation before deleting; the default is cancel.

### Bookmarks

One shared numbered list for all workspaces, stored in
`~/.local/share/fryvo/profiles/default/bookmarks.json` and read only by the
CLI (the daemon and QtWebEngine know nothing about bookmarks).

| Command | Description |
| --- | --- |
| `/fka <url> [title]` (`/f bookmark add`) | add a bookmark; if the URL exists, its title is updated (when non-empty) |
| `/fkl` (`/f bookmark list`) | show the numbered list |
| `/fkg <number>` (`/f bookmark go`) | open a bookmark by number in the active workspace |
| `/fkd <number>` (`/f bookmark del`) | delete a bookmark |
| `/fkc` (`/f bookmark clear`) | clear all bookmarks |
| `/fkx [file]` (`/f bookmark export`) | export to a JSON file; default `~/fryvo-bookmarks.json` |
| `/fki <file>` (`/f bookmark import`) | import a JSON file and merge with the current list |
| `/fkr <number> <title>` (`/f bookmark rename`) | change a bookmark's title |

- Maximum 500 bookmarks.
- URLs are normalized (`example.com` → `http://example.com`); titles collapse
  extra whitespace.
- Export writes a JSON array `[{"url": "...", "title": "..."}]` atomically
  with `0600` permissions. The parent directory must exist; pointing to a
  missing directory fails with `failed to write`. An empty list is exported as
  `[]`.
- Import validates every entry, skips invalid ones, updates titles of existing
  bookmarks, reports added/updated/duplicates/invalid counts and enforces the
  500 limit.
- A file exported on one machine can be moved to another and imported with
  `/fki marks.json` — this is the supported way to transfer bookmarks.
- `/fkd` and `/fkc` ask for `y/N` confirmation before deleting; the default is
  cancel.

### Password vault

Encrypted local vault at `~/.local/share/fryvo/vault/vault.json`. The vault
runs in the CLI process; the daemon only sees credentials during
`/f vault fill`, when the CLI sends login/password over the protected local
socket for the fill request. They are not written to disk or daemon logs.

| Command | Description |
| --- | --- |
| `/f vault init` | create the vault; master password is asked hidden twice |
| `/f vault add <site> [login]` | add/update an entry; password is asked hidden |
| `/f vault list` | list sites and logins (never passwords) |
| `/f vault get <site>` | show the password for a site |
| `/f vault copy <site>` | copy the password to the clipboard (wl-copy/xclip/xsel) |
| `/f vault del <site>` | delete an entry (asks for confirmation) |
| `/f vault gen [length]` | generate a strong password (default 20 chars) |
| `/f vault passwd` | change the master password and re-encrypt the vault |
| `/f vault lock` | lock the vault in this CLI process |
| `/f vault export [file]` | save an encrypted backup (default `~/fryvo-vault-backup.json`) |
| `/f vault import <file>` | merge entries from another encrypted vault |
| `/f vault fill [site|url]` | fill login and password on the active page |

Short subcommands: `f i a l g c d n p k x m`, e.g. `/f vault a site login`.
`/f vault fill` uses the active page URL (or the given site/URL), matches its
host against the entry domain (`site` or `url`) and fills the login/password
fields via JavaScript; it never submits the form. If several entries match,
the most exact one is used and you can pick another by naming it explicitly:
`/f vault fill github.com`.

**How protection works.** The master password is never stored: `scrypt`
(`n=32768, r=8, p=1`, random salt) derives the key and `AES-256-GCM`
encrypts the whole payload (sites, logins, passwords) with a fresh random
nonce on every save. The file reveals no plaintext site names or logins;
GCM's tag detects a wrong password without a separate hash. The file is
created with `0600`, the directory with `0700`, and writes are atomic.
Master and entry passwords are read via `getpass` (no echo), are not written
to CLI history (`history_input`/`history`), and never appear in command
arguments. The vault auto-locks after 300 seconds of inactivity
(`"vault_timeout"` in `config.json`, `0` disables it). A forgotten master
password cannot be recovered — that is the cost of not storing the key.
`/f vault del` requires `y/N` confirmation.

**What the vault does not do.** It protects the vault file and backups from
theft/reading by another user, but not from malware/keyloggers running as
your user, root, memory dumps while unlocked, or a weak master password.
Logins/cookies stored by websites in the Qt profile are separate from the
vault.

### Downloads

The daemon maintains the list in
`~/.local/share/fryvo/profiles/default/downloads.json`, so downloads are
visible from any workspace and any terminal.

| Command | Description |
| --- | --- |
| `/fdl` (`/f download list`) | latest 20 downloads, newest first |
| `/fdl all` | full history (up to 500 entries) |
| `/fdl cancel [number]` (`/fdl c`) | cancel an active download; without a number — the newest active one |
| `/fdl open [number] [folder]` (`/fdl o`) | open the file or its folder with the system opener |
| `/fdl retry [number]` (`/fdl r`) | navigate to the source URL again |

Numbers match `/fdl` (1 = newest). `cancel` talks to the daemon holding the
active `QWebEngineDownloadRequest`; `open` uses `xdg-open`/`gio` without a
shell; `retry` opens the URL again without recording history. Line format:
state marker, time, path (home directory shortened to `~`), file size on disk
(if the file exists), and source URL.

- `✓` — completed; if the file was removed manually, `(file missing)` is shown.
- `…` — downloading in progress.
- `✗` — cancelled.
- `⚠` — interrupted.
- `·` — unknown state.

Files are saved to the system downloads folder (`QStandardPaths.DownloadLocation`;
usually `~/Downloads`, but with localized XDG paths it may be e.g.
`~/Загрузки`). Existing files are never overwritten: ` (1)`, ` (2)`, etc. is
appended to the name. Private downloads are saved to disk but not recorded in
`downloads.json` and do not expose the URL or file name in the log. Entries beyond the last 500 are dropped.

### Web search engines

| Command | Description |
| --- | --- |
| `/fel` (`/f engine list`) | list engines; the active one is marked `●` |
| `/fes <name>` (`/f engine set`) | choose the default engine |
| `/fea <name> <template>` (`/f engine add`) | add or override an engine; template must contain `{q}` |
| `/fed <name>` (`/f engine del`) | remove an engine (built-ins can be removed too; asks for confirmation) |

Built-in engines:

| Name | Template | Alias |
| --- | --- | --- |
| `google` | `https://www.google.com/search?q={q}` | `g` |
| `duckduckgo` | `https://duckduckgo.com/?q={q}` | `ddg` |
| `bing` | `https://www.bing.com/search?q={q}` | `b` |
| `yandex` | `https://yandex.com/search/?text={q}` | `y` |

- Engine name: `[a-z0-9][a-z0-9_-]*`; alias names (`ddg`, `g`, `b`, `y`) are
  reserved.
- The query is URL-encoded and substituted for `{q}`.
- The active engine cannot be removed — switch to another one first.
- Removing an engine asks for `y/N` confirmation.
- Custom engines, overrides of built-ins, removed built-ins and the selected
  engine are saved in `config.json` (key `engines`). If the config is empty/
  corrupted or all engines were removed, the built-in presets are restored so
  the browser never lacks search.
- Example: `/fea startpage https://www.startpage.com/sp/search?query={q}`.

### RAM indicator

| Command | Description |
| --- | --- |
| `/f ram` or `/f memory` | show FRYVO memory (PSS/RSS) and free system memory |
| `/f ram on` / `/f ram off` | enable/disable the prompt indicator (saved in `config.json`) |
| `/f ram status` | same as `/f ram` |
| `/f lowram [on|off|auto|status]` | low-RAM mode: full unloading of sleeping pages and tight memory limits |
| `/f play [audio|480|720|1080] <url>` | YouTube/video in external `mpv` (requires `mpv` and `yt-dlp`) |

The indicator appears in the prompt after the workspace name:
`fryvo[main] RAM 312M>`. It sums PSS of the daemon and `QtWebEngineProcess`
processes in its session (shared pages counted once; RSS is used if
`smaps_rollup` is unavailable). Color depends on the free system memory ratio:
green, yellow below 20%, red below 10%. Values are cached for one second to
avoid scanning `/proc` on every keypress. In addition, parsing
`/proc/<pid>/stat` is cached per process for 5 seconds (the PID list from
`/proc` is still read every time, so new processes are found immediately):
a repeated snapshot reads stat only for the daemon and new PIDs while PSS of
active session processes stays fresh. `/fi` also prints RAM and system
memory. The indicator is enabled by default; `/f ram off` only hides it and
does not affect browsing.

### Low-RAM mode (1 GB RAM)

| Command | Description |
| --- | --- |
| `/f lowram` or `/f lowram status` | show the mode and current setting |
| `/f lowram on` / `/f lowram off` / `/f lowram auto` | force on/off or auto-detect (default `auto`) |

In `auto` mode low-RAM turns on when the system reports `<= 1.5 GB` RAM;
`FRYVO_LOW_RAM=1/0` overrides `config.json`. Restart the daemon after changing
it (`/f exit`, then open a page): Chromium flags apply at startup only. Unlike
normal mode, a hidden workspace **destroys the page and view completely** after
2 seconds (the `QtWebEngineProcess` renderer exits; URL/zoom/mute are saved and
restored on wake); a watchdog checks free RAM every 5 seconds and unloads all
sleeping workspaces when it drops below 10% (at least 64 MB); JS heap is
capped at 384 MB, disk/media caches at 16/8 MB, and bfcache, prefetch and the
spare renderer are disabled. The watchdog never closes the active visible
window, so the page you are reading is not lost. Current state is shown by
`/f ram status` and `/fi` as a `Low-RAM` line.

### Very weak machines: 1 GB RAM

Keeping GitHub, YouTube and Telegram Web all live in Chromium will not fit in
1 GB: a single renderer alone takes 300–450 MB PSS. A workable setup:

1. Enable **zram** (512–1024 MB, `zstd`/`lz4`) and `vm.swappiness=100`; use a
   light WM without a compositor (Openbox/i3/LXQt).
2. Keep only one active workspace in FRYVO; close the rest — in low-RAM mode
   they completely release the renderer. Browse GitHub in one workspace and
   use `git`/`gh` for code, issues and PRs where possible.
3. Play YouTube with `/f play 480 <url>` or directly:
   ```bash
   mpv --no-config      --ytdl-format="bv*[height<=480][vcodec^=avc1]+ba[acodec^=mp4a]/bv*[height<=480]+ba/b[height<=480]"      "https://youtube.com/watch?v=..."
   ```
   480p H.264 decodes in software and uses ~50–100 MB; 1080p VP9/AV1 on
   1 GB will thrash swap. Use `/f play audio` for music.
4. Run native Telegram Desktop (no Chromium engine) and close it when unused;
   Telegram Web in the browser is a fallback for one workspace with all other
   workspaces unloaded.

Check real usage with `/f ram status`: it sums PSS of the daemon and every
`QtWebEngineProcess`, so numbers are more honest than summing RSS.

### Why QtWebEngine/Chromium and not another engine

FRYVO is not a wrapper around an external browser: the daemon uses the
`QtWebEngine` API (`QWebEnginePage`, `QWebEngineProfile`, `QWebEngineView`,
request interceptor, settings, downloads and `LifecycleState`) in
`browser_manager.py`. Replacing the engine means rewriting that whole layer and
losing ready-made profiles, ad blocking and the IPC model. A qualitative
comparison for Linux and 1 GB RAM (exact RSS depends heavily on the page):

| Engine | Memory and architecture | Compatibility | Verdict for FRYVO |
| --- | --- | --- | --- |
| **QtWebEngine (Blink/V8)** | Multi-process, but with `--renderer-process-limit=1`, `--process-per-site` and low-RAM flags; a heavy active page still costs 300–450 MB PSS | Maximum: GitHub, YouTube, Telegram Web, modern JS/CSS | Already used; the best compromise for real sites |
| **WebKitGTK (WebKit2)** | Separate UI/Web/Network processes; may be lighter than Chromium on simple pages, but no guaranteed win on heavy SPAs | Good for simple sites; YouTube/Telegram and newer JS need testing; codecs depend on GStreamer | Would require rewriting the daemon with GTK/PyGObject; no clear 1 GB win |
| **Gecko (Firefox)** | Full browser with multiple processes; cannot be embedded into a PyQt window normally (GeckoView is Android, XUL embed removed) | Maximum | Only as an external browser via `xdg-open`; workspace/history integration is lost |
| **Electron / CEF** | Chromium plus an extra Node/CEF layer, usually heavier than QtWebEngine | Maximum | Worse for weak hardware, no reason to switch |
| **Old QtWebKit** | Lighter, but abandoned | No modern JS/media, security holes | Must not be used |
| **Servo / Ladybird** | Experimental engines with low usage on simple pages | Incomplete web compatibility, no stable Linux embedding API for Python | Not ready as the main browser |
| **NetSurf / Dillo / Lynx / w3m** | Tens of megabytes or less | No modern JS; GitHub/YouTube/Telegram Web do not work | Only as a separate fallback for reading documentation |

Bottom line: on 1 GB RAM it is wiser not to change the engine, but to **avoid
keeping several heavy Chromium pages alive at once**. That is what low-RAM mode
(full unloading of sleeping workspaces + watchdog), `/f play` via `mpv` and
`yt-dlp`, and native Telegram are for. WebKitGTK or Gecko make sense only as
separate external browsers when a particular site fails in QtWebEngine;
embedding them into FRYVO would be a separate large project with no guaranteed
memory savings.

### System commands

| Command | Description |
| --- | --- |
| `/fi` (`/f status`) | active workspace state: title, URL, engine, zoom, audio, window/sleep, RAM, system, ad blocker, load error |
| `/fh` (`/f help`) | full command help |
| `/fv` (`/f version`) | FRYVO version |
| `/fx` (`/f exit`) | close all windows and stop the daemon (exits FRYVO) |

`Ctrl+C` in the terminal exits only the CLI; the daemon and windows keep
running. This lets you close the terminal and reconnect to the same daemon by
starting the CLI again. `/f exit` (`/fx`) stops everything.

### Browser window hotkeys

| Keys | Action |
| --- | --- |
| `F11` | toggle window fullscreen |
| `Ctrl++`, `Ctrl+=` | zoom in |
| `Ctrl+-` | zoom out |
| `Ctrl+0` | reset zoom to 100% |
| `F5`, `Ctrl+R` | reload the page |
| `Alt+Left` | go back in page history |
| `Alt+Right` | go forward in page history |
| `Ctrl+Shift+R` | reload bypassing cache |
| `Ctrl+M` | toggle page audio (mute/unmute) |

Navigation keys (`F5`, `Ctrl+R`, `Alt+Left`, `Alt+Right`) call the same
`reload()`, `back()` and `forward()` methods as `/f reload`, `/f back` and
`/f forward`, and create no new windows or processes. Page fullscreen buttons (video players) and site fullscreen requests are
supported too. Requests for geolocation, camera, microphone and other
permissions are denied by default (there is no confirmation dialog in a
terminal); the denial is logged in `daemon.log`.

## Where data lives and how privacy is protected

All user data lives outside the project directory — in the home directory,
following XDG (paths can be overridden with `XDG_CONFIG_HOME`,
`XDG_DATA_HOME`, `XDG_STATE_HOME`). The repository contains no history,
cookies or profiles: `git status` stays clean, and `.gitignore` additionally
excludes temporary files, locks and exported bookmarks.

| What | Where |
| --- | --- |
| Settings (workspaces, active workspace, engines, adblock, RAM indicator) | `~/.config/fryvo/config.json` |
| User profile (name, language) | `~/.config/fryvo/profile.json` |
| Site permissions | `~/.config/fryvo/permissions.json` |
| Optional ad blocker list | `~/.config/fryvo/adblock.txt` |
| Ad blocker subscriptions | `~/.config/fryvo/adblock_subscriptions.json` and `~/.config/fryvo/adblock_subs/` |
| Browsing history | `~/.local/share/fryvo/profiles/default/history.json` |
| Bookmarks | `~/.local/share/fryvo/profiles/default/bookmarks.json` |
| Downloads list | `~/.local/share/fryvo/profiles/default/downloads.json` |
| Encrypted password vault | `~/.local/share/fryvo/vault/vault.json` (+ `vault.lock`) |
| Workspace state (URL, title, zoom, mute) | `~/.local/state/fryvo/workspaces.json` |
| Cookies, cache, Qt profile | `~/.local/state/fryvo/profiles/default/` |
| CLI↔daemon Unix socket | `~/.local/state/fryvo/fryvo.sock` |
| Daemon log (rotation 3×1 MiB) | `~/.local/state/fryvo/daemon.log` |
| Single-daemon lock (PID) | `~/.local/state/fryvo/daemon.lock` |
| CLI input history | `~/.local/state/fryvo/history_input` (prompt_toolkit) and/or `~/.local/state/fryvo/history` (readline) |
| Downloaded files | system downloads folder (usually `~/Downloads`) |

If `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME` are set, the
corresponding paths are inside them (`$XDG_CONFIG_HOME/fryvo`,
`$XDG_DATA_HOME/fryvo`, `$XDG_STATE_HOME/fryvo`).

### Permissions

On Linux settings, profile, history, bookmarks, downloads list, workspace
state, the vault and input history files are created with `0600` (owner
only), and data directories with `0700`. Permissions are also forced on
existing files/directories (including `.tmp` files and `daemon.log` after
rotation). The daemon socket and `daemon.log` are owner-only; IPC errors are
logged without the request body so private data does not leak into the log.
If you changed permissions manually or moved directories from another
machine, check them yourself:

```bash
ls -ld ~/.config/fryvo ~/.local/share/fryvo ~/.local/state/fryvo
ls -l ~/.config/fryvo ~/.local/share/fryvo/profiles/default ~/.local/state/fryvo
```

### Anti-tracking and privacy

- **Third-party cookies** are blocked via `cookieStore` in both shared and
  private profiles; first-party cookies keep working.
- **Headers**: every request gets `DNT: 1` and `Sec-GPC: 1`; cross-origin
  `Referer` is reduced to the origin (no path/query), and removed entirely in
  private windows.
- **Ping / hyperlink auditing** is blocked; `WebGL`, `DnsPrefetch` and
  `HyperlinkAuditing` are disabled; WebRTC is restricted to public interfaces
  (`WebRTCPublicInterfacesOnly`, `default_public_interface_only`) so local IPs
  are not exposed.
- **Chromium**: Privacy Sandbox features (`Topics`, `Fledge`,
  `BrowsingTopics`, `AttributionReporting`, etc.), background networking,
  sync, component updates, domain reliability, client-side phishing detection
  and the crash reporter are disabled (`--no-pings`, `--disable-breakpad`,
  etc.). This adds no processes and barely affects RAM.
- **`/fp logout`** additionally clears `localStorage`/`sessionStorage` of open
  pages and removes the shared profile's `Local Storage`, `IndexedDB`,
  `Service Worker`, `databases` and `WebStorage` directories.

### Private workspaces

Private workspaces do not write history, do not save page state, zoom or mute
to disk, and are not written to `config.json`. Their cookies and cache live
only in memory (explicit `NoPersistentCookies`, `MemoryHttpCache`, and
`StoreInMemory` permissions); on window close cookies, cache and visited links
are wiped explicitly and the profile is released. Files downloaded there stay
in the downloads folder (an explicit user action) but are not added to `/fdl`,
and their names are not logged. Private page URLs are not written to history
or regular `daemon.log` messages; permission denials and load errors for
private pages are logged without URL or origin. Cross-origin `Referer` is also
removed in private windows.

Important: a private workspace is isolated from the shared profile, but it is
**not** an anonymizer/VPN. Sites still see your IP address, and your ISP/local
network still sees connections. FRYVO's private mode hides local traces
(cookies, cache, history) and nothing more.

### Moving data and backups

- **Bookmarks:** `/fkx marks.json` on the old device, transfer the file,
  `/fki marks.json` on the new one.
- **Password vault:** `/f vault export backup.json` on the old device,
  transfer the file, `/f vault import backup.json` on the new one (the file is
  encrypted with the master password, which is asked hidden on import).
- **History, settings, workspaces:** copy the needed files from the table
  above while FRYVO is stopped (`/f exit`) to avoid an inconsistent copy.
- **Cookies/logins:** live in `~/.local/state/fryvo/profiles/default/`. Copy
  the whole directory only when the daemon is stopped; avoid transferring a
  profile between different users/machines unless necessary.
- There is no automatic sync between devices — everything is local.

### Reset and cleanup

Stop FRYVO with `/f exit` before touching files. Then delete selectively:

```bash
# reset workspace/engine settings
rm ~/.config/fryvo/config.json
# reset profile (name/language)
rm ~/.config/fryvo/profile.json
# clear history (all workspaces)
rm ~/.local/share/fryvo/profiles/default/history.json
# clear bookmarks
rm ~/.local/share/fryvo/profiles/default/bookmarks.json
# clear downloads list
rm ~/.local/share/fryvo/profiles/default/downloads.json
# forget window state (URL/zoom/mute)
rm ~/.local/state/fryvo/workspaces.json
# delete Qt profile cookies/cache/logins
rm -rf ~/.local/state/fryvo/profiles/default
```

Full reset of all data (except downloaded files):

```bash
rm -rf ~/.config/fryvo ~/.local/share/fryvo ~/.local/state/fryvo
```

If a history/bookmarks/downloads file is corrupted, FRYVO does not silently
overwrite it; it moves it aside with a `.bad` suffix and starts empty. Such
files can be removed manually.

## Architecture

```
terminal (fryvo.cli)
  │  CommandParser, SessionManager, HistoryManager, ...
  │  JSON requests over Unix socket ~/.local/state/fryvo/fryvo.sock
  ▼
daemon (fryvo.browser_manager, PyQt6 + QtWebEngine)
  │  IPCBridge marshals calls onto the Qt main thread
  ▼
SessionWindow windows (one per workspace)
```

- `fryvo/cli.py` — CLI entry point, daemon startup/check, input.
- `fryvo/browser_manager.py` — Qt daemon: windows, profiles, navigation, IPC.
- `fryvo/core/command_parser.py` — command execution.
- `fryvo/core/cmdparse.py` — vim-like line parser (`/f3b` → `back ×3`).
- `fryvo/core/completion.py` — pure Tab completion (`complete(line, cursor, ctx)`).
- `fryvo/core/inputline.py` — input highlighting, suggestions and completion menu (prompt_toolkit).
- `fryvo/core/ipc.py` — Unix socket between CLI and daemon.
- `fryvo/core/session_manager.py` — workspaces.
- `fryvo/core/url_detect.py` — URL detection and normalization.
- `fryvo/core/lock.py` — file locks (flock) for the daemon and config.
- `fryvo/core/adblock.py` — ad blocker rules and thread-safe state;
  `memory.py` — RAM snapshot from `/proc` for the indicator;
  `lowram.py` — low-RAM auto-detection and settings; `render.py` — Chromium
  flags and software/hardware rendering selection; `player.py` — external
  `mpv`/`yt-dlp` launcher for `/f play`.
- `fryvo/core/search_engines.py`, `history_manager.py`, `bookmarks.py`,
  `downloads.py`, `profile.py`, `vault.py`, `privacy.py`, `permissions.py`,
  `config.py`, `paths.py`, `colors.py` — search, history, bookmarks,
  downloads, profile, encrypted vault, privacy, site permissions, settings,
  paths, styling.

CLI and daemon are separate processes. On startup the CLI checks the socket:
if a live daemon does not answer `ping`, the stale socket is removed and a new
daemon is launched (`python3 -m fryvo.browser_manager` with rendering flags).
The daemon holds the `daemon.lock` file lock, so only one instance runs at a
time; multiple CLI terminals can control one daemon. All Qt-object access from
the IPC thread is marshalled to the main thread via `IPCBridge`; requests are
size-limited (1 MiB) and connections have timeouts so a stuck client does not
block other commands.

## RAM, performance and rendering

FRYVO is optimized for low memory usage:

- **One renderer process** for all workspaces: Chromium flags
  `--renderer-process-limit=1 --process-per-site` and JS heap limit
  `--js-flags=--max-old-space-size=512` (384 MB in low-RAM mode).
- **Renderer crash recovery**: if the renderer process terminates with an
  error (for example after running out of memory on a heavy SPA), the visible
  page reloads automatically with a 1→2→4…30 s backoff instead of staying
  gray; a hidden window recovers when it is shown again.
- **Unneeded services disabled**: background networking, component updates,
  sync, extensions, translate, MediaRouter, optimization hints, spellcheck and
  profile push service.
- **WebGL, Accelerated 2D Canvas, DNS prefetch and hyperlink auditing are
  disabled**, and hardware GPU is off by default (see below).
- **Low-RAM mode**: at `<= 1.5 GB` RAM or with `/f lowram on`, a sleeping
  page is destroyed completely (not only `Discarded`) and a watchdog guards
  against memory pressure; see "Very weak machines" for details.
- **Lazy window creation**: `/fwc` alone does not create a `QWebEnginePage`;
  the window and page appear on first use/navigation.
- **Sleeping workspaces**: hiding or closing a normal window switches the page
  to `LifecycleState.Discarded`; the renderer frees memory. Reopening/`/fwu`
  brings the page back.
- **CLI keeps bookmarks and downloads out of memory**: they are read only when
  the corresponding command runs. History is reloaded from disk for operations,
  and config transactions re-read `config.json` under a lock.
- **PSS indicator**: shared libraries are not double-counted in the combined
  memory of the daemon and `QtWebEngineProcess`.
- **Fewer syscalls**: the RAM snapshot caches `/proc/<pid>/stat` parsing for
  5 seconds, and the ad blocker caches URL match results in a 512-entry LRU
  cache (cleared on `/fa reload`).

### Software and hardware rendering

**Software rendering is used by default**: `cli.py` starts QtWebEngine with
`--disable-gpu`, `--disable-gpu-compositing`, `--disable-software-rasterizer`
and `LIBGL_ALWAYS_SOFTWARE=1`. This is for stability on hybrid graphics
(Intel/AMD + NVIDIA) and in virtual machines, where QtWebEngine's hardware GPU
context sometimes causes artifacts or hangs.

If hardware GPU works reliably on your machine and you want to enable it, set
`FRYVO_GPU=1` **before starting** `run.sh`/`fryvo`, after stopping the old
daemon with `/f exit`:

```bash
/f exit        # in the CLI, if the daemon is already running
FRYVO_GPU=1 ./run.sh
```

In hardware mode `--disable-gpu`, `--disable-gpu-compositing`,
`--disable-software-rasterizer` and `LIBGL_ALWAYS_SOFTWARE` are removed; the
other low-memory flags remain. Values `1`, `true`, `yes`, `on`
(case-insensitive) enable GPU; anything else (including `0`, `false`, `no`,
`auto`) selects software mode. If you see artifacts, a black window or hangs,
unset `FRYVO_GPU` and restart FRYVO. The variable applies only to a newly
started daemon: changing it while the old daemon is running has no effect.
Any user-set `QTWEBENGINE_CHROMIUM_FLAGS` is overwritten by the selected flag
set when launched through the CLI (`fryvo/core/render.py`).

## Environment variables

| Variable | Purpose |
| --- | --- |
| `FRYVO_GPU=1` (or `true`/`yes`/`on`) | enable hardware rendering instead of software (daemon restart required) |
| `FRYVO_LOW_RAM=1/0` (or `true`/`false`) | force low-RAM mode on/off (overrides `config.json`; daemon restart required) |
| `XDG_CONFIG_HOME` | base config directory (default `~/.config`); FRYVO uses `$XDG_CONFIG_HOME/fryvo` |
| `XDG_DATA_HOME` | base data directory (default `~/.local/share`); FRYVO uses `$XDG_DATA_HOME/fryvo` |
| `XDG_STATE_HOME` | base state directory (default `~/.local/state`); FRYVO uses `$XDG_STATE_HOME/fryvo` |
| `NO_COLOR=1` | disable colors in output and highlighting |
| `FRYVO_COLOR=0` | same as `NO_COLOR` (FRYVO-specific) |
| `TERM=dumb` | colorless terminal; colors are disabled automatically |
| `DISPLAY`, `WAYLAND_DISPLAY`, `XDG_SESSION_TYPE` | regular Linux graphical session variables; Qt needs them to open a window |
| `QT_QPA_PLATFORM=offscreen` | for tests/headless runs only (see development section); do not set it for real use |

Colors are also disabled automatically when stdout is not a terminal (for
example redirected to a file or pipe). With colors disabled, `prompt_toolkit`
input is not used; plain `input()`/`readline` remains.

## Troubleshooting

### `Error: Failed to start Browser Manager Daemon`

The CLI prints the last lines of `~/.local/state/fryvo/daemon.log`. Inspect the
full log:

```bash
tail -n 50 ~/.local/state/fryvo/daemon.log
```

Common causes:

1. **Missing Python/Qt system libraries.** Check imports:

   ```bash
   ./venv/bin/python -c "import PyQt6.QtWebEngineWidgets, prompt_toolkit, cryptography; print('ok')"
   ```

   If you get `ModuleNotFoundError`, reinstall dependencies:

   ```bash
   rm -rf venv
   ./run.sh
   ```

   (Removing `venv` is safe: user data lives outside the project.)

2. **Missing system library for Qt.** A typical log message:
   `qt.qpa.plugin: Could not load the Qt platform plugin "xcb" ...` or
   `libxcb-cursor.so.0: cannot open shared object file`. Install the XCB/GL
   packages from the installation section. Find the exact missing libraries:

   ```bash
   PLUGIN="$(./venv/bin/python -c 'import PyQt6, pathlib; print(pathlib.Path(PyQt6.__file__).parent / "Qt6" / "plugins" / "platforms" / "libqxcb.so")')"
   echo "$PLUGIN"
   ldd "$PLUGIN" | grep "not found"
   ```

   Lines containing `not found` identify the missing packages.

3. **No graphical session.** If `DISPLAY` and `WAYLAND_DISPLAY` are empty
   (SSH without X11 forwarding, console without `startx`/Wayland), no window
   can open. Run FRYVO from a graphical session or configure X11/Wayland
   forwarding. Offscreen tests exist for headless checks (development
   section), but a real browser is not usable in that mode.

4. **Very slow first launch.** Downloading PyQt6-WebEngine and the first
   QtWebEngine initialization can take time; wait for dependency installation
   and startup to finish. If the CLI did not see the daemon within 5 seconds,
   check whether the daemon actually started using the log; re-running
   `./run.sh` will connect to the already running daemon.

### Stale socket after a crash

If the daemon was killed (`kill -9`, power loss), a socket may remain in
`~/.local/state/fryvo/` with nobody answering. On the next launch the CLI
checks `ping`, removes the dead socket and starts a new daemon. Manually (with
FRYVO stopped):

```bash
rm -f ~/.local/state/fryvo/fryvo.sock
```

Do not delete `daemon.lock` while a live daemon is running — that could allow
a second instance to start. If the daemon is definitely not running, it can be
removed too.

### Vulkan/GLX warnings in the log

In headless/offscreen tests and on some systems without hardware GL you may
see lines such as:

```
This plugin does not support createPlatformVulkanInstance
QVulkanInstance: Failed to initialize Vulkan
GLX: No XCB Connection.
```

In software mode these are usually harmless: Chromium renders through
software. If the window really opens and pages render, ignore the warnings. If
the window is black/empty, check the GL/XCB system libraries and make sure
software mode is used (no `FRYVO_GPU`).

### Window does not appear on Wayland

FRYVO/Qt may use XWayland or native Wayland. If the process is alive but no
window appears, try launching with the explicit X11 platform plugin (with
XWayland/X11 installed):

```bash
QT_QPA_PLATFORM=xcb ./run.sh
```

(If `DISPLAY` is not set in a Wayland session, XWayland usually sets it
automatically; check `echo $DISPLAY`.) For native Wayland you can try
`QT_QPA_PLATFORM=wayland`, but stability depends on the Qt version and
compositor.

### Daemon does not stop or processes remain

Inside FRYVO run `/f exit` (`/fx`). It closes all windows and calls
`app.quit()`. `Ctrl+C` in the terminal exits only the CLI — that is expected
behavior, not a hang. If the CLI is already closed but the daemon remains, find
and terminate it:

```bash
pgrep -af fryvo.browser_manager
pkill -f fryvo.browser_manager
```

After a crash remove the stale socket if necessary (see above).

### Page does not load / load error

`/fi` shows `Error: failed to load <url>` if the last load failed. Check the
URL, network, DNS, proxy/VPN. The ad blocker never blocks main-frame
navigation, but it can block individual scripts/frames of a page; if a site is
broken by blocking, try `/fa off`, reload the page, then re-enable `/fa on` if
desired. User rules can be re-read with `/fa reload`.

### Audio, clipboard, downloads or login do not work

- **Audio:** check `/fi` (the `Audio: muted` line) and `/fm off`. System audio
  must work in a normal browser/player; QtWebEngine needs `alsa-lib` from the
  dependencies section.
- **Downloads:** files are saved to the system downloads folder (usually
  `~/Downloads`). Check `/fdl` and folder permissions. If a file with that name
  already exists, `name (1).ext` is created; existing files are never
  overwritten. In a private workspace the file is saved but intentionally does
  not appear in `/fdl`.
- **Login:** normal workspaces use the shared profile
  `~/.local/state/fryvo/profiles/default/`. If the profile is corrupted or you
  want a fresh start, stop FRYVO (`/fx`) and remove that directory. Private
  workspaces do not see shared-profile logins.
- **Language change did not apply:** `/fp set lang ru` updates the language
  and reloads open `http/https` pages. If the daemon was unavailable, the CLI
  suggests restarting FRYVO. Static/already-loaded pages may still need a
  normal reload `/fr`.

### Bookmarks/export do not work

Check permissions on `~/.local/share/fryvo/profiles/default/` and free disk
space. For `/fkx /missing/dir/marks.json` create the directory first
(`mkdir -p`) — export does not create intermediate directories. If
`bookmarks.json` is corrupted it is moved aside as `bookmarks.json.bad`; you
can repair the old file manually or import bookmarks again via `/fki`.

### History or saved state is missing

History is recorded only for successful `http/https` loads in normal
workspaces; private workspaces keep none. Window state (`workspaces.json`) is
saved for normal workspaces; if the state directory is not writable, the
browser does not crash but state is not saved. Check permissions and the
daemon log.

### Multiple terminals at once

Multiple CLIs can connect to one daemon. Config, history, bookmarks and the
downloads list are protected by file locks (flock) and atomic file replacement,
so changes from different terminals should not clobber each other. Private
workspaces live only in the memory of a specific CLI process: they will not
appear in another terminal's workspace list (although the daemon may keep
their windows until `/f exit`).

## Development and tests

Project layout:

```
run.sh                  launcher: venv, dependencies, fryvo.cli
requirements.txt        runtime dependencies (PyQt6, PyQt6-WebEngine, prompt_toolkit, cryptography)
pyproject.toml          package metadata, `fryvo` console script, pytest config
fryvo/
  cli.py                CLI, daemon startup, input
  browser_manager.py    Qt daemon (windows, profiles, IPC, downloads, window lifecycle)
  core/
    command_parser.py   commands and help
    cmdparse.py         vim-like command parsing
    completion.py       Tab completion
    inputline.py        prompt_toolkit input
    ipc.py              Unix socket
    session_manager.py  workspaces
    history_manager.py  history
    bookmarks.py        bookmarks
    downloads.py        downloads list
    profile.py          user profile
    vault.py            encrypted password vault (AES-256-GCM + scrypt)
    privacy.py          lightweight privacy (cookies, DNT/GPC, Referer)
    search_engines.py   search engines
    adblock.py          ad blocker
    memory.py           memory from /proc
    render.py           Chromium/GPU flags
    config.py           config.json with flock
    paths.py            XDG paths
    lock.py             flock
    colors.py           colors and highlighting
    url_detect.py       URL detection
tests/                  pytest tests and offscreen scripts
```

Install dev dependencies and run unit tests:

```bash
source venv/bin/activate
pip install pytest          # or pip install -e ".[dev]"
python -m pytest -q
```

Qt logic (find in page, zoom, bookmarks, downloads, audio, STOP, hard reload,
ad blocker, sleeping windows and RAM usage) is additionally covered by
offscreen scripts without a real display:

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
bookmark export/import (`/fkx`, `/fki`), file download and its appearance in
`/fdl`, audio (`/fm on|off|toggle`, `/fi`), `/ft` on a real slow load,
`/f reload hard` (the server receives a `no-cache` request and a new page
version), sleeping workspaces, and that window/`QtWebEngineProcess` counts do
not grow and daemon RSS stays within a few MiB. `offscreen_zoom.py` also checks
that workspace zoom and audio are written to `workspaces.json` and restored by
a new window. `offscreen_find.py` checks find-in-page
(`next`/`prev`/`clear`).

Useful pre-commit checks:

```bash
./venv/bin/python -m compileall -q fryvo tests
bash -n run.sh
```

GPL v3 license headers are inserted by `add_license_header.py` (run from the
repository root; without an argument it prints usage). The project version is
stored in `fryvo/__init__.py` and duplicated in `README.md` and
`README.en.md`.

## License and contacts

Copyright (C) 2026 FRYVONYX

FRYVO-BROWSER is free software licensed under the
GNU General Public License v3.0 (GPL-3.0-or-later). Any derivative work must
keep the same license and preserve the original author's copyright notice.
See the [LICENSE](LICENSE) file.

- Repository: https://github.com/sajfullaevamir83-del/FRYVO-BROWSER
- Issues and suggestions: https://github.com/sajfullaevamir83-del/FRYVO-BROWSER/issues
