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

"""Где FRYVO хранит данные пользователя.

Всё лежит в домашней папке пользователя, а не в папке проекта, поэтому
история, куки и прочее не могут попасть в git-репозиторий.

Единый источник путей для всех модулей (CLI, IPC, демон, история, профиль),
чтобы сокет, логи, настройки и профиль браузера не разъезжались по разным
папкам. Учитываются XDG-переменные окружения.

  config  ~/.config/fryvo        настройки (config.json, profile.json)
  data    ~/.local/share/fryvo   пользовательские данные (история)
  state   ~/.local/state/fryvo   состояние и рантайм (сокет, логи, профиль
                                 браузера, история ввода)
"""
import os
from pathlib import Path

DEFAULT_PROFILE = "default"


def _xdg(env, default):
    base = os.environ.get(env) or str(Path.home() / default)
    return Path(base) / "fryvo"


def config_dir():
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_home():
    return _xdg("XDG_DATA_HOME", ".local/share")


def state_home():
    return _xdg("XDG_STATE_HOME", ".local/state")


def config_path():
    return config_dir() / "config.json"


def profile_path():
    return config_dir() / "profile.json"


def profile_data_dir(profile=DEFAULT_PROFILE):
    """Папка данных профиля: ~/.local/share/fryvo/profiles/<профиль>."""
    return data_home() / "profiles" / profile


def browser_profile_dir(profile=DEFAULT_PROFILE):
    """Папка Qt-профиля браузера (куки, кеш): ~/.local/state/fryvo/profiles/<профиль>."""
    return state_home() / "profiles" / profile


def legacy_session_dir(profile=DEFAULT_PROFILE):
    """Старая схема (отдельный Qt-профиль на окно) для переезда."""
    return state_home() / "sessions" / profile


def socket_path():
    return state_home() / "fryvo.sock"


def daemon_log_path():
    return state_home() / "daemon.log"


def daemon_lock_path():
    return state_home() / "daemon.lock"


def readline_history_path():
    return state_home() / "history"


def input_history_path():
    return state_home() / "history_input"


def workspaces_state_path():
    return state_home() / "workspaces.json"


def permissions_path():
    return config_dir() / "permissions.json"


def ensure_private_dir(path):
    """Создать каталог и принудительно выставить ему 0700.

    mode у os.makedirs не меняет права уже существующего каталога, поэтому
    chmod делаем явно: иначе после старых версий или ручного переноса
    приватные данные могут остаться доступны другим пользователям.
    """
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def harden_fd(fd, mode=0o600):
    """Выставить права уже открытому файлу (в т.ч. старому .tmp)."""
    try:
        os.fchmod(fd, mode)
    except OSError:
        pass


def harden_file(path, mode=0o600):
    """Выставить права существующему файлу, игнорируя ошибки."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass
