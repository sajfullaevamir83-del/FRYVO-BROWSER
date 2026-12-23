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

"""Разрешения сайтов (камера, микрофон, геолокация и т.п.).

Хранилище общее для обычных пространств и лежит в
~/.config/fryvo/permissions.json. Приватные пространства используют
только память процесса и ничего не пишут на диск.
"""
import contextlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from fryvo.core.lock import FileLock
from fryvo.core.paths import ensure_private_dir, harden_fd

# Канонические имена совпадают с QWebEnginePage.Feature.
FEATURE_ALIASES = {
    "media-audio": "MediaAudioCapture",
    "media_audio": "MediaAudioCapture",
    "microphone": "MediaAudioCapture",
    "mic": "MediaAudioCapture",
    "audio": "MediaAudioCapture",
    "media-video": "MediaVideoCapture",
    "media_video": "MediaVideoCapture",
    "camera": "MediaVideoCapture",
    "video": "MediaVideoCapture",
    "media-audio-video": "MediaAudioVideoCapture",
    "media_audio_video": "MediaAudioVideoCapture",
    "camera-microphone": "MediaAudioVideoCapture",
    "geolocation": "Geolocation",
    "location": "Geolocation",
    "notifications": "Notifications",
    "notification": "Notifications",
    "clipboard": "ClipboardReadWrite",
    "clipboard-read-write": "ClipboardReadWrite",
    "mouse-lock": "MouseLock",
    "mouselock": "MouseLock",
    "local-fonts": "LocalFontsAccess",
    "fonts": "LocalFontsAccess",
    "desktop-video": "DesktopVideoCapture",
    "screen": "DesktopVideoCapture",
    "desktop-audio": "DesktopAudioCapture",
    "desktop-audio-video": "DesktopAudioVideoCapture",
    "desktop": "DesktopAudioVideoCapture",
}

# Короткие имена для вывода в CLI.
FEATURE_LABELS = {
    "MediaAudioCapture": "media-audio",
    "MediaVideoCapture": "media-video",
    "MediaAudioVideoCapture": "media-audio-video",
    "Geolocation": "geolocation",
    "Notifications": "notifications",
    "ClipboardReadWrite": "clipboard",
    "MouseLock": "mouse-lock",
    "LocalFontsAccess": "local-fonts",
    "DesktopVideoCapture": "desktop-video",
    "DesktopAudioCapture": "desktop-audio",
    "DesktopAudioVideoCapture": "desktop-audio-video",
}

_CANONICAL = {name.lower(): name for name in FEATURE_LABELS}
_CANONICAL.update({
    alias.lower(): canonical for alias, canonical in FEATURE_ALIASES.items()
})


def normalize_feature(name):
    """'camera'/'MediaVideoCapture' -> 'MediaVideoCapture' или None."""
    if not isinstance(name, str):
        return None
    key = name.strip().lower()
    if not key:
        return None
    return _CANONICAL.get(key)


def feature_label(name):
    """Каноническое имя -> короткое имя для CLI."""
    return FEATURE_LABELS.get(name, str(name))


def feature_names():
    """Публичные короткие имена для справки и дополнения."""
    seen = []
    for value in FEATURE_LABELS.values():
        if value not in seen:
            seen.append(value)
    return seen


def normalize_origin(value):
    """URL/хост -> 'scheme://host[:port]' или None.

    Путь, query и fragment отбрасываются: разрешение действует на origin.
    """
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
        scheme = (parts.scheme or "").lower()
        host = (parts.hostname or "").lower().rstrip(".")
        if scheme not in ("http", "https") or not host:
            return None
        port = parts.port
    except ValueError:
        return None
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default = 443 if scheme == "https" else 80
    if port is not None and port != default:
        return f"{scheme}://{host}:{port}"
    return f"{scheme}://{host}"


class PermissionStore:
    """Персистентные разрешения обычных пространств (JSON под flock)."""

    def __init__(self, path=None):
        from fryvo.core.paths import permissions_path

        self.path = Path(path) if path else permissions_path()
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self._data = None

    @contextlib.contextmanager
    def _locked(self):
        ensure_private_dir(self.path.parent)
        lock = FileLock(self.lock_path)
        try:
            lock.acquire()
        except OSError:
            yield
            return
        try:
            yield
        finally:
            lock.release()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        result = {}
        for origin, features in raw.items():
            clean_origin = normalize_origin(origin)
            if clean_origin is None or not isinstance(features, dict):
                continue
            cleaned = {}
            for feature, allowed in features.items():
                canonical = normalize_feature(feature)
                if canonical is not None and isinstance(allowed, bool):
                    cleaned[canonical] = allowed
            if cleaned:
                result[clean_origin] = cleaned
        return result

    def _write(self, data):
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            ensure_private_dir(self.path.parent)
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            harden_fd(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            return True
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return False

    def entries(self):
        with self._locked():
            self._data = self._load()
            return self._data

    def decision(self, origin, feature):
        """True/False для сохранённого решения или None, если его нет."""
        clean_origin = normalize_origin(origin)
        canonical = normalize_feature(feature)
        if clean_origin is None or canonical is None:
            return None
        data = self.entries()
        value = data.get(clean_origin, {}).get(canonical)
        return value if isinstance(value, bool) else None

    def set(self, origin, feature, allowed):
        clean_origin = normalize_origin(origin)
        canonical = normalize_feature(feature)
        if clean_origin is None:
            raise ValueError("invalid origin")
        if canonical is None:
            raise ValueError("unknown permission feature")
        with self._locked():
            data = self._load()
            features = data.setdefault(clean_origin, {})
            features[canonical] = bool(allowed)
            self._write(data)
            self._data = data
        return clean_origin, canonical

    def clear(self, origin=None):
        with self._locked():
            data = self._load()
            if origin is None:
                removed = sum(len(v) for v in data.values())
                data = {}
            else:
                clean_origin = normalize_origin(origin)
                if clean_origin is None:
                    raise ValueError("invalid origin")
                removed = len(data.pop(clean_origin, {}))
            if removed:
                self._write(data)
            self._data = data
        return removed


def matching_origin(value):
    """origin URL-адреса страницы (для сопоставления с сохранёнными)."""
    return normalize_origin(value)
