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
    assert "--js-flags=--max-old-space-size=256" in flags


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
