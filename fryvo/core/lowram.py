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

"""Режим экономии ОЗУ для очень слабых машин (1-1.5 ГБ ОЗУ).

Режим включается автоматически, если система видит не больше
LOW_RAM_THRESHOLD_BYTES оперативной памяти. Его можно явно включить или
выключить в config.json (ключ "low_ram": true/false/"auto") либо переменной
окружения FRYVO_LOW_RAM=1/0 (она имеет приоритет над конфигом).
"""
import os

from fryvo.core import memory

# 1.5 GiB: машины с 1 ГБ ОЗУ (и округлённые 1-1.5 ГБ) попадают сюда.
LOW_RAM_THRESHOLD_BYTES = 1536 * 1024 * 1024
MODE_AUTO = "auto"

_TRUE_VALUES = ("1", "true", "yes", "on", "enable", "enabled")
_FALSE_VALUES = ("0", "false", "no", "off", "disable", "disabled")


def _config_data(config):
    if config is None:
        return {}
    data = getattr(config, "data", config)
    return data if isinstance(data, dict) else {}


def configured_mode(config=None):
    """Значение настройки: True, False или "auto" (по умолчанию)."""
    value = _config_data(config).get("low_ram", MODE_AUTO)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in _TRUE_VALUES:
            return True
        if low in _FALSE_VALUES:
            return False
        if low in (MODE_AUTO, "default", ""):
            return MODE_AUTO
    return MODE_AUTO


def mode_label(mode):
    """Человекочитаемая подпись настройки: on / off / auto."""
    if mode is True:
        return "on"
    if mode is False:
        return "off"
    return MODE_AUTO


def system_is_low_ram(total=None, threshold=LOW_RAM_THRESHOLD_BYTES):
    """True, если доступная системе память не больше порога."""
    if total is None:
        total = memory.system_memory().get("system_total")
    return bool(
        isinstance(total, (int, float))
        and not isinstance(total, bool)
        and 0 < total <= threshold
    )


def low_ram_enabled(
    config=None,
    env=None,
    total=None,
    threshold=LOW_RAM_THRESHOLD_BYTES,
):
    """Итоговое решение: env FRYVO_LOW_RAM > config.low_ram > автодетект."""
    source = os.environ if env is None else env
    raw = source.get("FRYVO_LOW_RAM")
    if raw is not None:
        low = str(raw).strip().lower()
        if low in _TRUE_VALUES:
            return True
        if low in _FALSE_VALUES:
            return False

    mode = configured_mode(config)
    if isinstance(mode, bool):
        return mode
    return system_is_low_ram(total=total, threshold=threshold)


def env_for_launch(config=None, env=None, total=None):
    """Переменные для запуска демона: фиксируют решение и флаги Chromium.

    Возвращает (low_ram, FRYVO_LOW_RAM). Решение вычисляется один раз в CLI,
    чтобы флаги Chromium и поведение демона (выгрузка страниц, watchdog)
    гарантированно совпадали.
    """
    low = low_ram_enabled(config=config, env=env, total=total)
    return low, ("1" if low else "0")
