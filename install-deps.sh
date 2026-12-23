#!/bin/bash
# Устанавливает системные пакеты, без которых QtWebEngine (PyQt6) не запустится.
# Это отдельный необязательный шаг: run.sh ставит только Python-зависимости в venv.
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: ./install-deps.sh [--dry-run] [--yes|-y] [--help|-h]

Installs the Linux system packages required by FRYVO's QtWebEngine browser:
Python 3 with venv/pip and the native Qt/Chromium libraries (X11/XCB,
OpenGL/EGL, xkbcommon, fontconfig, NSS/NSPR, D-Bus, ALSA).

The Python wheels from requirements.txt do not include these native system
libraries. Without them Qt may fail to load the "xcb" platform plugin or the
browser window may not start. This script detects the distribution from
/etc/os-release, shows what it is going to install, asks for confirmation,
and uses sudo when not running as root.

It does NOT install Git, curl/unzip, the project's Python dependencies or
anything into the project's venv. After it finishes, run ./run.sh.

Options:
  --dry-run     show detected distribution, packages and commands; change nothing
  -y, --yes     do not ask for confirmation (for automation)
  -h, --help    show this help

You can also install the packages manually - see README.md ("Установка с нуля").
EOF
}

DRY_RUN=0
ASSUME_YES=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run)
            DRY_RUN=1
            ;;
        -y|--yes)
            ASSUME_YES=1
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            echo >&2
            usage >&2
            exit 2
            ;;
    esac
    shift
done

if [[ ! -r /etc/os-release ]]; then
    echo "Error: /etc/os-release not found; this script supports Linux distributions only." >&2
    echo "Install the packages from README.md manually." >&2
    exit 1
fi

# shellcheck disable=SC1091
. /etc/os-release
DISTRO_ID="${ID:-unknown}"
DISTRO_LIKE="${ID_LIKE:-}"
DISTRO_LABEL="${PRETTY_NAME:-$DISTRO_ID}"
distro_ids=" ${DISTRO_ID,,} ${DISTRO_LIKE,,} "

MANAGER=""
case "$distro_ids" in
    *" debian "*|*" ubuntu "*)
        MANAGER="apt"
        ;;
    *" fedora "*|*" rhel "*|*" centos "*)
        MANAGER="dnf"
        ;;
    *" arch "*|*" archlinux "*)
        MANAGER="pacman"
        ;;
    *" opensuse "*|*" suse "*|*" sles "*)
        MANAGER="zypper"
        ;;
esac

if [[ -z "$MANAGER" ]]; then
    # Неизвестный дистрибутив: пробуем определить по доступному менеджеру.
    for candidate in "apt-get:apt" "dnf:dnf" "pacman:pacman" "zypper:zypper"; do
        binary="${candidate%%:*}"
        if command -v "$binary" >/dev/null 2>&1; then
            MANAGER="${candidate##*:}"
            break
        fi
    done
fi

if [[ -z "$MANAGER" ]]; then
    echo "Error: unsupported distribution: $DISTRO_LABEL" >&2
    echo "Supported package managers: apt-get, dnf, pacman, zypper." >&2
    echo "Install the Qt/Chromium system packages from README.md manually." >&2
    exit 1
fi

case "$MANAGER" in
    apt)
        PACKAGE_MANAGER_BIN="apt-get"
        ;;
    dnf)
        PACKAGE_MANAGER_BIN="dnf"
        ;;
    pacman)
        PACKAGE_MANAGER_BIN="pacman"
        ;;
    zypper)
        PACKAGE_MANAGER_BIN="zypper"
        ;;
esac

if ! command -v "$PACKAGE_MANAGER_BIN" >/dev/null 2>&1; then
    echo "Error: package manager '$PACKAGE_MANAGER_BIN' was not found." >&2
    exit 1
fi

SUDO=()
if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    if command -v sudo >/dev/null 2>&1; then
        SUDO=(sudo)
    elif (( DRY_RUN )); then
        # Для показа команд в --dry-run sudo может отсутствовать в системе.
        SUDO=(sudo)
    else
        echo "Error: root privileges are required, but 'sudo' is not installed." >&2
        echo "Run this script as root or install the packages manually (see README.md)." >&2
        exit 1
    fi
fi

Apt_alsa_package() {
    # В Ubuntu 24.04+ и новых Debian пакет ALSA называется libasound2t64.
    if command -v apt-cache >/dev/null 2>&1 && apt-cache show libasound2t64 >/dev/null 2>&1; then
        printf '%s\n' "libasound2t64"
    elif command -v apt-cache >/dev/null 2>&1 && apt-cache show libasound2 >/dev/null 2>&1; then
        printf '%s\n' "libasound2"
    elif [[ "$DISTRO_ID" == "ubuntu" && "${VERSION_ID:-}" =~ ^(2[4-9]|[3-9][0-9])\. ]]; then
        printf '%s\n' "libasound2t64"
    elif [[ "$DISTRO_ID" == "debian" && "${VERSION_ID:-}" =~ ^([1-9][3-9]|[1-9][0-9][0-9])$ ]]; then
        printf '%s\n' "libasound2t64"
    else
        printf '%s\n' "libasound2"
    fi
}

APT_BASE_PACKAGES=(
    python3 python3-venv python3-pip
    libgl1 libegl1 libfontconfig1 libdbus-1-3 libnss3 libnspr4
    libxkbcommon0 libxkbcommon-x11-0
    libx11-xcb1 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1
    libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-shm0
    libxcb-sync1 libxcb-xfixes0 libxcb-xinerama0 libxcb-xkb1
    libxcb-glx0 libxcb-dri3-0 libxcb-present0 libxshmfence1
    libxcomposite1 libxdamage1 libxfixes3 libxi6 libxrandr2 libxrender1
    libxtst6 libxcursor1
)

case "$MANAGER" in
    apt)
        APT_ALSA_PACKAGE="$(Apt_alsa_package)"
        PACKAGES=("${APT_BASE_PACKAGES[@]}" "$APT_ALSA_PACKAGE")
        ;;
    dnf)
        PACKAGES=(
            python3 python3-pip python3-virtualenv
            mesa-libGL mesa-libEGL fontconfig dbus-libs nss nspr alsa-lib
            libxkbcommon libxkbcommon-x11
            xcb-util xcb-util-cursor xcb-util-image xcb-util-keysyms
            xcb-util-renderutil xcb-util-wm
            libXcomposite libXdamage libXfixes libXi libXrandr libXrender
            libXtst libXcursor
        )
        ;;
    pacman)
        PACKAGES=(
            python python-pip
            mesa fontconfig dbus nss nspr alsa-lib
            libxkbcommon libxkbcommon-x11
            xcb-util xcb-util-cursor xcb-util-image xcb-util-keysyms
            xcb-util-renderutil xcb-util-wm
            libxcomposite libxdamage libxfixes libxi libxrandr libxrender
            libxtst libxcursor
        )
        ;;
    zypper)
        PACKAGES=(
            python3 python3-pip python3-virtualenv
            libGL1 libEGL1 fontconfig libdbus-1-3 mozilla-nss mozilla-nspr alsa-lib
            libxkbcommon0 libxkbcommon-x11-0
            xcb-util-cursor xcb-util-image xcb-util-keysyms
            xcb-util-renderutil xcb-util-wm
            libXcomposite1 libXdamage1 libXfixes3 libXi6 libXrandr2 libXrender1
            libXtst6 libXcursor1
        )
        ;;
esac

run_cmd() {
    if (( DRY_RUN )); then
        printf '  '
        printf '%q ' "$@"
        printf '\n'
    else
        "$@"
    fi
}

echo "FRYVO system dependencies installer"
echo
echo "Why this is needed:"
echo "  FRYVO's Python packages (PyQt6, PyQt6-WebEngine, prompt_toolkit) are"
echo "  installed by run.sh into ./venv. But QtWebEngine is a native Qt/Chromium"
echo "  component and also needs system libraries: X11/XCB, OpenGL/EGL, xkbcommon,"
echo "  fontconfig, NSS/NSPR, D-Bus and ALSA. Python wheels cannot provide them."
echo "  Without these packages Qt may fail to load the 'xcb' platform plugin, or"
echo "  the browser window may not open or may crash."
echo
echo "This script will install only these required system packages."
echo "It does NOT install Git or download tools, does NOT install Python packages"
echo "into venv, and does NOT touch your user data or project files."
echo "After it finishes, run ./run.sh to install Python dependencies and start FRYVO."
echo
echo "Detected distribution: $DISTRO_LABEL (package manager: $MANAGER)"
echo "Packages to install:"
printf '  %s\n' "${PACKAGES[*]}"
echo
echo "Command(s) to run:"
if [[ "$MANAGER" == "apt" ]]; then
    run_cmd "${SUDO[@]}" apt-get update
    run_cmd "${SUDO[@]}" apt-get install -y "${PACKAGES[@]}"
elif [[ "$MANAGER" == "dnf" ]]; then
    run_cmd "${SUDO[@]}" dnf install -y "${PACKAGES[@]}"
elif [[ "$MANAGER" == "pacman" ]]; then
    run_cmd "${SUDO[@]}" pacman -S --needed --noconfirm "${PACKAGES[@]}"
elif [[ "$MANAGER" == "zypper" ]]; then
    run_cmd "${SUDO[@]}" zypper --non-interactive install "${PACKAGES[@]}"
fi

if (( DRY_RUN )); then
    echo
    echo "Dry run: no changes were made."
    exit 0
fi

if (( ASSUME_YES == 0 )); then
    echo
    printf 'Install these packages? [y/N] '
    if ! read -r answer; then
        echo
        echo "Cancelled (no input). Re-run with --yes for non-interactive use."
        exit 1
    fi
    case "$answer" in
        y|Y|yes|Yes|YES|д|Д|да|Да|ДА)
            ;;
        *)
            echo "Cancelled."
            exit 1
            ;;
    esac
fi

echo
echo "Installing system packages..."
if [[ "$MANAGER" == "apt" ]]; then
    run_cmd "${SUDO[@]}" apt-get update
    # После обновления индексов ещё раз выбираем правильное имя ALSA-пакета.
    PACKAGES=("${APT_BASE_PACKAGES[@]}" "$(Apt_alsa_package)")
    run_cmd "${SUDO[@]}" apt-get install -y "${PACKAGES[@]}"
elif [[ "$MANAGER" == "dnf" ]]; then
    run_cmd "${SUDO[@]}" dnf install -y "${PACKAGES[@]}"
elif [[ "$MANAGER" == "pacman" ]]; then
    run_cmd "${SUDO[@]}" pacman -S --needed --noconfirm "${PACKAGES[@]}"
elif [[ "$MANAGER" == "zypper" ]]; then
    run_cmd "${SUDO[@]}" zypper --non-interactive install "${PACKAGES[@]}"
fi

echo
echo "System dependencies installed. Next step: run ./run.sh"
