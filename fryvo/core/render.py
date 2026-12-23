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
COMMON_FLAGS = (
    "--renderer-process-limit=1 --process-per-site "
    "--disable-features=SitePerProcess,Translate,MediaRouter,OptimizationHints,"
    "InterestCohort,Topics,Fledge,BrowsingTopics,AttributionReporting,"
    "PrivacySandboxSettings4,PrivateAggregationApi,NetworkTimeServiceQuerying "
    "--disable-background-networking --disable-component-update --disable-sync "
    "--disable-default-apps --disable-extensions "
    "--disable-domain-reliability --disable-client-side-phishing-detection "
    "--disable-breakpad --no-pings "
    "--force-webrtc-ip-handling-policy=default_public_interface_only "
    "--js-flags=--max-old-space-size=256"
)

SOFTWARE_FLAGS = (
    "--disable-gpu --disable-gpu-compositing --disable-software-rasterizer "
)

GPU_FLAGS = COMMON_FLAGS
CHROMIUM_FLAGS = SOFTWARE_FLAGS + COMMON_FLAGS

_TRUE_VALUES = ("1", "true", "yes", "on")


def gpu_enabled(env=None):
    """Включён ли аппаратный рендеринг (FRYVO_GPU=1/true/yes/on)."""
    source = os.environ if env is None else env
    value = str(source.get("FRYVO_GPU", "")).strip().lower()
    return value in _TRUE_VALUES


def chromium_flags(env=None):
    """Строка QTWEBENGINE_CHROMIUM_FLAGS для выбранного режима."""
    return GPU_FLAGS if gpu_enabled(env) else CHROMIUM_FLAGS
