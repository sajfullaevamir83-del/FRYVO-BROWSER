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

"""Внешний плеер для YouTube на слабом железе: mpv + yt-dlp.

Chromium-страница YouTube легко занимает 250-500 МБ, тогда как mpv на
480p AVC тратит в разы меньше и не держит QtWebEngine renderer. Команда
запускает mpv отдельным процессом в фоне; браузер и его workspace'ы не
затрагиваются.
"""
import shutil
import subprocess

from fryvo.core.url_detect import looks_like_url, normalize_url

QUALITIES = ("audio", "480", "720", "1080")
DEFAULT_QUALITY = "480"
PLAY_USAGE = "Usage: /F PLAY [audio|480|720|1080] <url>"
INSTALL_HINT = "sudo apt install mpv yt-dlp"


class PlayerError(RuntimeError):
    pass


def parse_request(args):
    """Разобрать "[quality] <url>" и вернуть (нормализованный url, quality)."""
    raw = (args or "").strip()
    if not raw:
        raise ValueError(PLAY_USAGE)
    parts = raw.split(None, 1)
    if len(parts) == 2 and parts[0].lower() in QUALITIES:
        quality = parts[0].lower()
        target = parts[1].strip()
    else:
        quality = DEFAULT_QUALITY
        target = raw
    if not looks_like_url(target):
        raise ValueError(PLAY_USAGE)
    url = normalize_url(target)
    if not isinstance(url, str) or not url.lower().startswith(
        ("http://", "https://")
    ):
        raise ValueError("Only http:// and https:// URLs can be played.")
    return url, quality


def ytdl_format(quality):
    """Формат yt-dlp: на слабом железе H.264/AVC (avc1) и небольшое разрешение."""
    if quality == "audio":
        return "bestaudio/best"
    try:
        height = int(quality)
    except (TypeError, ValueError):
        height = int(DEFAULT_QUALITY)
    return (
        f"bv*[height<={height}][vcodec^=avc1]+ba[acodec^=mp4a]/"
        f"bv*[height<={height}][vcodec^=avc1]/"
        f"b[height<={height}][vcodec^=avc1]/"
        f"bv*[height<={height}]+ba/b[height<={height}]/b"
    )


def build_command(url, quality=DEFAULT_QUALITY):
    cmd = [
        "mpv",
        "--no-config",
        "--really-quiet",
        f"--ytdl-format={ytdl_format(quality)}",
    ]
    if quality == "audio":
        cmd.append("--no-video")
    cmd.append(url)
    return cmd


def launch(url, quality=DEFAULT_QUALITY, popen=None, find_tool=None):
    """Запустить mpv в фоне; вернуть Popen. Не использует shell."""
    popen = popen or subprocess.Popen
    find_tool = find_tool or shutil.which
    missing = [tool for tool in ("mpv", "yt-dlp") if not find_tool(tool)]
    if missing:
        raise PlayerError(
            f"Missing {', '.join(missing)}. Install: {INSTALL_HINT}"
        )
    cmd = build_command(url, quality)
    try:
        return popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError as exc:
        raise PlayerError(f"Failed to start mpv: {exc}") from exc
