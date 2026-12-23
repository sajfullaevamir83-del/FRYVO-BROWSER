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

from fryvo.core import render


def test_software_rendering_is_default():
    assert render.gpu_enabled({}) is False
    flags = render.chromium_flags({})
    assert "--disable-gpu" in flags
    assert "--disable-gpu-compositing" in flags
    assert "--renderer-process-limit=1" in flags
    assert "--js-flags=--max-old-space-size=512" in flags


def test_gpu_mode_is_opt_in_via_environment():
    for value in ("1", "true", "YES", " on "):
        env = {"FRYVO_GPU": value}
        assert render.gpu_enabled(env) is True
        flags = render.chromium_flags(env)
        assert "--disable-gpu" not in flags
        assert "--renderer-process-limit=1" in flags


def test_unknown_gpu_values_keep_software_mode():
    for value in ("", "0", "false", "no", "auto"):
        assert render.gpu_enabled({"FRYVO_GPU": value}) is False
        assert "--disable-gpu" in render.chromium_flags({"FRYVO_GPU": value})


def test_privacy_flags_are_present_and_lightweight():
    for env in ({}, {"FRYVO_GPU": "1"}):
        flags = render.chromium_flags(env)
        assert "--no-pings" in flags
        assert "--disable-domain-reliability" in flags
        assert "--disable-client-side-phishing-detection" in flags
        assert "--disable-breakpad" in flags
        assert "--force-webrtc-ip-handling-policy=default_public_interface_only" in flags
        assert "Topics" in flags and "Fledge" in flags and "BrowsingTopics" in flags
        assert "--renderer-process-limit=1" in flags


def test_low_ram_flags_tighten_heap_cache_and_background_work():
    flags = render.chromium_flags({}, low_ram=True)
    assert "--js-flags=--max-old-space-size=384" in flags
    assert "--max-old-space-size=512" not in flags
    assert "--disk-cache-size=16777216" in flags
    assert "--media-cache-size=8388608" in flags
    for feature in (
        "SpareRendererForSitePerProcess",
        "BackForwardCache",
        "NoStatePrefetch",
    ):
        assert feature in flags
    assert "--renderer-process-limit=1" in flags
    assert "--disable-gpu" in flags


def test_low_ram_flags_combine_with_gpu_mode():
    flags = render.chromium_flags({"FRYVO_GPU": "1"}, low_ram=True)
    assert "--disable-gpu" not in flags
    assert "--js-flags=--max-old-space-size=384" in flags


def test_normal_mode_keeps_defaults():
    flags = render.chromium_flags({}, low_ram=False)
    assert "--js-flags=--max-old-space-size=512" in flags
    assert "--disk-cache-size" not in flags
