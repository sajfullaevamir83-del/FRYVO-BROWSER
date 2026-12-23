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

from fryvo.core import lowram

GB = 1024**3


def test_auto_detects_one_gb_machine():
    assert lowram.low_ram_enabled(env={}, total=GB) is True
    assert lowram.low_ram_enabled(env={}, total=int(1.5 * GB)) is True
    assert lowram.low_ram_enabled(env={}, total=4 * GB) is False
    assert lowram.low_ram_enabled(env={}, total=None) is False


def test_env_overrides_config_and_detection():
    cfg = {"low_ram": True}
    assert lowram.low_ram_enabled(cfg, env={"FRYVO_LOW_RAM": "0"}, total=GB) is False
    cfg = {"low_ram": False}
    assert lowram.low_ram_enabled(cfg, env={"FRYVO_LOW_RAM": "1"}, total=8 * GB) is True
    # непонятное значение env не ломает автоопределение
    assert lowram.low_ram_enabled({}, env={"FRYVO_LOW_RAM": "maybe"}, total=GB) is True


def test_config_modes_and_booleans():
    assert lowram.configured_mode({}) == "auto"
    assert lowram.configured_mode({"low_ram": True}) is True
    assert lowram.configured_mode({"low_ram": False}) is False
    assert lowram.configured_mode({"low_ram": "auto"}) == "auto"
    assert lowram.configured_mode({"low_ram": "bad"}) == "auto"
    assert lowram.configured_mode({"low_ram": "on"}) is True
    assert lowram.configured_mode({"low_ram": "off"}) is False
    assert lowram.mode_label(True) == "on"
    assert lowram.mode_label(False) == "off"
    assert lowram.mode_label("auto") == "auto"


class FakeConfig:
    def __init__(self, data):
        self.data = data


def test_env_for_launch_pins_resolved_value():
    low, value = lowram.env_for_launch(
        FakeConfig({"low_ram": "auto"}), env={}, total=GB
    )
    assert low is True
    assert value == "1"
    low, value = lowram.env_for_launch(
        FakeConfig({"low_ram": False}), env={}, total=GB
    )
    assert low is False
    assert value == "0"
