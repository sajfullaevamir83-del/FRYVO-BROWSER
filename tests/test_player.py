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

import pytest

from fryvo.core import player


def test_parse_request_default_and_quality():
    assert player.parse_request("youtube.com/watch?v=abc") == (
        "http://youtube.com/watch?v=abc",
        "480",
    )
    assert player.parse_request("https://youtu.be/abc") == (
        "https://youtu.be/abc",
        "480",
    )
    assert player.parse_request("720 https://youtu.be/abc") == (
        "https://youtu.be/abc",
        "720",
    )
    assert player.parse_request("AUDIO youtube.com/watch?v=abc") == (
        "http://youtube.com/watch?v=abc",
        "audio",
    )


def test_parse_request_rejects_bad_input():
    for bad in ("", "just words", "480", "audio", "ftp://example.com/x"):
        with pytest.raises(ValueError):
            player.parse_request(bad)


def test_ytdl_format_prefers_avc_and_height():
    fmt = player.ytdl_format("480")
    assert "height<=480" in fmt
    assert "vcodec^=avc1" in fmt
    assert player.ytdl_format("audio") == "bestaudio/best"


def test_build_command_audio_and_video():
    video = player.build_command("https://youtu.be/x", "720")
    assert video[0] == "mpv"
    assert "--no-video" not in video
    assert any(arg.startswith("--ytdl-format=") and "height<=720" in arg for arg in video)
    assert video[-1] == "https://youtu.be/x"

    audio = player.build_command("https://youtu.be/x", "audio")
    assert "--no-video" in audio
    assert any(arg == "--ytdl-format=bestaudio/best" for arg in audio)


def test_launch_requires_mpv_and_ytdlp():
    calls = []

    def fake_popen(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return "process"

    with pytest.raises(player.PlayerError) as exc:
        player.launch(
            "https://youtu.be/x",
            popen=fake_popen,
            find_tool=lambda name: None,
        )
    assert "mpv" in str(exc.value) and "yt-dlp" in str(exc.value)
    assert calls == []


def test_launch_spawns_mpv_without_shell():
    calls = []

    def fake_popen(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return "process"

    result = player.launch(
        "https://youtu.be/x",
        "480",
        popen=fake_popen,
        find_tool=lambda name: "/usr/bin/" + name,
    )
    assert result == "process"
    cmd, kwargs = calls[0]
    assert cmd[0] == "mpv"
    assert kwargs["stdin"] is player.subprocess.DEVNULL
    assert kwargs["stdout"] is player.subprocess.DEVNULL
    assert kwargs["stderr"] is player.subprocess.DEVNULL
    assert kwargs["start_new_session"] is True
