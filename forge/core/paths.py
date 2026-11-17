"""Где FORGE хранит данные пользователя.

Всё лежит в домашней папке пользователя, а не в папке проекта, поэтому
история, куки и прочее не могут попасть в git-репозиторий.
"""
import os
from pathlib import Path

DEFAULT_PROFILE = "default"


def data_home():
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "forge"


def profile_data_dir(profile=DEFAULT_PROFILE):
    """Папка данных профиля: ~/.local/share/forge/profiles/<профиль>."""
    return data_home() / "profiles" / profile
