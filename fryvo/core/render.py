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

"""Флаги Chromium и выбор режима рендеринга для демона FRYVO.

По умолчанию включён программный рендеринг: на гибридной графике
аппаратный GPU-контекст QtWebEngine иногда ломается (Vulkan/EGL
"Context lost"), и страница перестаёт реагировать на клики. Для машин,
где GPU работает стабильно, можно включить аппаратный режим переменной
окружения FRYVO_GPU=1 - это снимает --disable-gpu и LIBGL_ALWAYS_SOFTWARE.
"""
import os

# Минимум лишнего расхода ОЗУ и телеметрии: один renderer на все workspace,
# без фоновых сервисов и рекламных/трекинговых подсистем Privacy Sandbox,
# с ограничением JS-кучи.
BASE_FEATURES = (
    "SitePerProcess",
    "Translate",
    "MediaRouter",
    "OptimizationHints",
    "InterestCohort",
    "Topics",
    "Fledge",
    "BrowsingTopics",
    "AttributionReporting",
    "PrivacySandboxSettings4",
    "PrivateAggregationApi",
    "NetworkTimeServiceQuerying",
)

# Дополнительно для очень слабых машин (1 ГБ ОЗУ): не держим запасной
# renderer, bfcache и предзагрузку страниц, ограничиваем дисковый/медиа кеш.
LOW_RAM_FEATURES = (
    "SpareRendererForSitePerProcess",
    "BackForwardCache",
    "PreconnectToSearch",
    "NetworkPrediction",
    "NoStatePrefetch",
)
# Слишком маленький лимит V8 (раньше было 96 МБ) заставляет тяжёлые SPA
# (Gemini, Telegram Web) падать всем renderer-процессом с SIGTRAP/кодом 133.
# Держим запас, но оставляем ограничение как защиту от бесконечного роста.
LOW_RAM_JS_HEAP_MB = 384
NORMAL_JS_HEAP_MB = 512
LOW_RAM_DISK_CACHE_BYTES = 16 * 1024 * 1024
LOW_RAM_MEDIA_CACHE_BYTES = 8 * 1024 * 1024


def _common_flags(low_ram=False):
    features = BASE_FEATURES + (LOW_RAM_FEATURES if low_ram else ())
    heap = LOW_RAM_JS_HEAP_MB if low_ram else NORMAL_JS_HEAP_MB
    flags = [
        "--renderer-process-limit=1",
        "--process-per-site",
        "--disable-features=" + ",".join(features),
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-sync",
        "--disable-default-apps",
        "--disable-extensions",
        "--disable-domain-reliability",
        "--disable-client-side-phishing-detection",
        "--disable-breakpad",
        "--no-pings",
        "--force-webrtc-ip-handling-policy=default_public_interface_only",
        f"--js-flags=--max-old-space-size={heap}",
    ]
    if low_ram:
        flags += [
            f"--disk-cache-size={LOW_RAM_DISK_CACHE_BYTES}",
            f"--media-cache-size={LOW_RAM_MEDIA_CACHE_BYTES}",
        ]
    return flags


COMMON_FLAGS = " ".join(_common_flags(False))

SOFTWARE_FLAGS = (
    "--disable-gpu --disable-gpu-compositing --disable-software-rasterizer"
)

GPU_FLAGS = COMMON_FLAGS
CHROMIUM_FLAGS = SOFTWARE_FLAGS + " " + COMMON_FLAGS

_TRUE_VALUES = ("1", "true", "yes", "on")


def gpu_enabled(env=None):
    """Включён ли аппаратный рендеринг (FRYVO_GPU=1/true/yes/on)."""
    source = os.environ if env is None else env
    value = str(source.get("FRYVO_GPU", "")).strip().lower()
    return value in _TRUE_VALUES


def chromium_flags(env=None, low_ram=False):
    """Строка QTWEBENGINE_CHROMIUM_FLAGS для выбранного режима.

    low_ram включает дополнительные ограничения памяти; вызывающий код
    решает это через fryvo.core.lowram.low_ram_enabled(). По умолчанию
    режим выключен, чтобы не менять поведение тестов и обычных машин.
    """
    common = " ".join(_common_flags(bool(low_ram)))
    if gpu_enabled(env):
        return common
    return SOFTWARE_FLAGS + " " + common
