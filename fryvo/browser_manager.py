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

import sys
import os
import time
import re
import json
import math
import shutil
import threading
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from PyQt6.QtWidgets import QApplication, QMainWindow
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import (
    QWebEngineProfile,
    QWebEnginePage,
    QWebEngineSettings,
    QWebEngineDownloadRequest,
    QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestInfo,
)
from PyQt6.QtGui import QKeySequence, QShortcut
from fryvo.core.profile import ProfileStore, build_accept_language, normalize_lang
from fryvo.core.history_manager import HistoryManager
from fryvo.core.downloads import DownloadManager
from fryvo.core.adblock import AdBlockController, enabled_from_config
from fryvo.core.lowram import low_ram_enabled
from fryvo.core.memory import system_memory
from fryvo.core.config import ConfigStore
from fryvo.core import privacy
from fryvo.core.permissions import (
    PermissionStore,
    feature_label,
    normalize_feature,
    normalize_origin,
)
from fryvo.core.url_detect import normalize_url
from PyQt6.QtCore import (
    QUrl,
    Qt,
    QObject,
    pyqtSignal,
    QTimer,
    QStandardPaths,
    QEventLoop,
)
from fryvo.core.ipc import start_ipc_server
from fryvo.core.lock import FileLock, LockHeldError
from fryvo.core.paths import (
    browser_profile_dir,
    ensure_private_dir,
    harden_fd,
    harden_file,
    legacy_session_dir,
    daemon_log_path,
    daemon_lock_path,
    workspaces_state_path,
)

log = logging.getLogger("fryvo.daemon")


class _PrivateRotatingFileHandler(RotatingFileHandler):
    """RotatingFileHandler, который держит 0600 и после каждой ротации.

    Штатный обработчик создаёт новый файл через open() с правами по
    umask (обычно 0644), поэтому после первого rollover лог становился
    читаемым другими пользователями.
    """

    def _open(self):
        stream = super()._open()
        harden_file(self.baseFilename, 0o600)
        return stream


def setup_logging():
    """Лог демона в файл: stdout/stderr уходят в DEVNULL при запуске из CLI,
    поэтому без файла падения QtWebEngine и ошибки IPC остаются невидимыми."""
    path = daemon_log_path()
    try:
        ensure_private_dir(path.parent)
        # Лог не растёт бесконечно: 3 файла по 1 МиБ.
        handler = _PrivateRotatingFileHandler(
            path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        harden_file(path, 0o600)
    except OSError:
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)

    def _excepthook(etype, value, tb):
        log.error("Unhandled exception", exc_info=(etype, value, tb))

    sys.excepthook = _excepthook
    log.info("Daemon starting (pid %d)", os.getpid())

# Must match fryvo.core.session_manager's validation - workspace names come
# from the CLI, so keep them to a safe, boring charset.
_NAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')

# Must be set BEFORE QApplication is constructed, or QtWebEngine can
# crash/render incorrectly on some GPU drivers.
QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)


_shared_profile = None

# Блокировщик рекламы: контроллер один, перехватчиков два (обычный и
# приватный) - разный Referer. Включённость подтягивается из config.json
# в main(); по умолчанию реклама блокируется.
adblock = AdBlockController()
_adblock_interceptor = None
_private_adblock_interceptor = None

# Профили приватных пространств. Держим ссылки, пока жива страница:
# в Qt профиль нельзя удалять раньше страницы.
_private_profiles = set()

# Разрешения обычных пространств (общий профиль). Приватные хранят
# разрешения только в памяти процесса.
_permission_store = None
_private_permissions = {}


def _get_permission_store():
    global _permission_store
    if _permission_store is None:
        _permission_store = PermissionStore()
    return _permission_store


def _permission_allowed(session, private, origin, feature):
    """Разрешён ли запрос: только явное сохранённое/сессионное 'allow'."""
    clean_origin = normalize_origin(origin)
    if clean_origin is None:
        return False
    if private:
        overrides = _private_permissions.get(session, {})
        return overrides.get((clean_origin, feature)) is True
    try:
        return _get_permission_store().decision(clean_origin, feature) is True
    except Exception:
        log.exception("Failed to read site permissions")
        return False


def _set_permission(session, private, origin, feature, allowed):
    """Сохранить разрешение (обычное) или запомнить в памяти (приватное)."""
    clean_origin = normalize_origin(origin)
    canonical = normalize_feature(feature)
    if clean_origin is None:
        return None, None, "invalid origin"
    if canonical is None:
        return None, None, "unknown permission feature"
    if private:
        overrides = _private_permissions.setdefault(session, {})
        overrides[(clean_origin, canonical)] = bool(allowed)
        win = windows.get(session)
        if win is not None:
            win.permission_overrides[(clean_origin, canonical)] = bool(allowed)
    else:
        _get_permission_store().set(clean_origin, canonical, bool(allowed))
    return clean_origin, canonical, None


def _permission_entries(private=False, session="main"):
    if private:
        overrides = _private_permissions.get(session, {})
        source = {
            origin: {feature: allowed}
            for (origin, feature), allowed in overrides.items()
        }
    else:
        source = _get_permission_store().entries()
    result = []
    for origin, features in source.items():
        for feature, allowed in features.items():
            result.append({
                "origin": origin,
                "feature": feature_label(feature),
                "canonical": feature,
                "allowed": bool(allowed),
            })
    result.sort(key=lambda item: (item["origin"], item["feature"]))
    return result


class AdBlockInterceptor(QWebEngineUrlRequestInterceptor):
    """Перехватчик запросов QtWebEngine: block() для рекламы и трекеров,
    плюс лёгкие заголовки приватности (DNT, Sec-GPC, Referer)."""

    def __init__(self, private=False):
        super().__init__()
        self.private = bool(private)

    def interceptRequest(self, info):
        try:
            resource_type = info.resourceType()
            # Hyperlink auditing (a ping) - чистый трекинг кликов.
            ping = getattr(
                QWebEngineUrlRequestInfo.ResourceType, "ResourceTypePing", None
            )
            if ping is not None and resource_type == ping:
                info.block(True)
                return
            try:
                target = info.requestUrl().toString()
                first_party = info.firstPartyUrl().toString()
                for name, value in privacy.privacy_headers(
                    first_party, target, private=self.private
                ).items():
                    info.setHttpHeader(name.encode("ascii"), value.encode("ascii"))
            except Exception:
                # Старый Qt без setHttpHeader или кривой URL - не роняем
                # запрос, просто пропускаем заголовки приватности.
                pass
            # Не блокируем сам переход по адресу: пользователь должен
            # иметь возможность открыть сайт, даже если он в списке.
            if resource_type == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame:
                return
            if adblock.should_block(info.requestUrl().toString()):
                info.block(True)
        except Exception:
            # Сетевой поток не должен падать из-за одной ошибки.
            log.exception("Ad block interceptor failed")


def _install_cookie_privacy(profile):
    """Блокировать сторонние cookies (без новых процессов и памяти)."""
    get_store = getattr(profile, "cookieStore", None)
    if get_store is None:
        return
    try:
        store = get_store()
        if store is not None:
            store.setCookieFilter(privacy.allow_cookie_request)
    except Exception:
        log.exception("Failed to install cookie privacy filter")


def _install_adblock(profile, private=False):
    """Повесить перехватчик и cookie-фильтр на профиль (общий или приватный)."""
    global _adblock_interceptor, _private_adblock_interceptor
    if private:
        if _private_adblock_interceptor is None:
            _private_adblock_interceptor = AdBlockInterceptor(private=True)
        interceptor = _private_adblock_interceptor
    else:
        if _adblock_interceptor is None:
            _adblock_interceptor = AdBlockInterceptor()
        interceptor = _adblock_interceptor
    profile.setUrlRequestInterceptor(interceptor)
    _install_cookie_privacy(profile)


def _all_profiles():
    """Общий профиль и профили открытых приватных окон (без дублей)."""
    profiles = []
    seen = set()
    try:
        shared = get_shared_profile()
    except Exception:
        shared = None
    for profile in [shared] + [
        getattr(win, "profile", None) for win in list(windows.values())
    ]:
        if profile is None:
            continue
        marker = id(profile)
        if marker in seen:
            continue
        seen.add(marker)
        profiles.append(profile)
    return profiles


def _clear_cookie_script(origin):
    """JS: удалить доступные из document.cookie куки текущего origin."""
    return (
        "(function(origin) {\n"
        "  try {\n"
        "    if (location.origin !== origin) return false;\n"
        "    var cookies = document.cookie ? document.cookie.split(';') : [];\n"
        "    for (var i = 0; i < cookies.length; i++) {\n"
        "      var name = cookies[i].split('=')[0].trim();\n"
        "      if (!name) continue;\n"
        "      document.cookie = name + '=;expires=Thu, 01 Jan 1970 00:00:00 GMT;path=/';\n"
        "    }\n"
        "    return true;\n"
        "  } catch (e) { return false; }\n"
        "})(" + json.dumps(origin) + ")"
    )


def _clear_site_script(origin):
    """JS: очистить cookies, localStorage, sessionStorage, Cache и IndexedDB."""
    return (
        "(function() {\n"
        "  var origin = " + json.dumps(origin) + ";\n"
        "  var result = {ok: false, cookies: false, storage: false};\n"
        "  try {\n"
        "    if (location.origin !== origin) return result;\n"
        "    var cookies = document.cookie ? document.cookie.split(';') : [];\n"
        "    for (var i = 0; i < cookies.length; i++) {\n"
        "      var name = cookies[i].split('=')[0].trim();\n"
        "      if (!name) continue;\n"
        "      document.cookie = name + '=;expires=Thu, 01 Jan 1970 00:00:00 GMT;path=/';\n"
        "    }\n"
        "    result.cookies = true;\n"
        "    localStorage.clear();\n"
        "    sessionStorage.clear();\n"
        "    if (window.caches && caches.keys) {\n"
        "      caches.keys().then(function(keys) {\n"
        "        keys.forEach(function(k) { caches.delete(k); });\n"
        "      }).catch(function() {});\n"
        "    }\n"
        "    if (indexedDB && indexedDB.databases) {\n"
        "      indexedDB.databases().then(function(dbs) {\n"
        "        (dbs || []).forEach(function(db) {\n"
        "          if (db && db.name) indexedDB.deleteDatabase(db.name);\n"
        "        });\n"
        "      }).catch(function() {});\n"
        "    }\n"
        "    result.storage = true;\n"
        "    result.ok = true;\n"
        "  } catch (e) {}\n"
        "  return result;\n"
        "})()"
    )


def _windows_for_origin(origin):
    clean = normalize_origin(origin)
    if clean is None:
        return []
    result = []
    for win in list(windows.values()):
        try:
            if win.current_url() and normalize_origin(win.current_url()) == clean:
                result.append(win)
        except RuntimeError:
            continue
    return result


def _release_private_profile(profile):
    _private_profiles.discard(profile)
    try:
        profile.deleteLater()
    except RuntimeError:
        # При завершении процесса C++-объект профиля может быть уже удалён
        # (порядок разрушения Qt-объектов не гарантирован) - это не ошибка.
        pass


# ---------- скачивания ----------

# Активные QWebEngineDownloadRequest: нужны для /fdl cancel. Запись
# удаляется при завершении/отмене/обрыве загрузки.
_active_downloads = {}


def _download_key(download):
    return id(download)


def _forget_download(download):
    _active_downloads.pop(_download_key(download), None)


def _cancel_active_download(path=None, url=None):
    """Отменить активную загрузку по пути или URL; True если отменили."""
    for key, entry in list(_active_downloads.items()):
        if path is not None and entry.get("path") != path:
            continue
        if url is not None and entry.get("url") != url:
            continue
        download = entry.get("download")
        try:
            download.cancel()
        except Exception:
            log.exception("Failed to cancel download")
        _active_downloads.pop(key, None)
        return True
    return False


def _downloads_dir():
    """Папка для скачанных файлов: XDG Downloads или ~/Downloads."""
    location = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DownloadLocation
    )
    if not location:
        location = os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(location, exist_ok=True)
    return location


def _unique_download_name(directory, filename):
    """Не перезаписываем существующие файлы: report.pdf -> report (1).pdf."""
    filename = os.path.basename(filename or "").strip() or "download"
    base, ext = os.path.splitext(filename)
    candidate = os.path.join(directory, filename)
    n = 1
    while os.path.exists(candidate):
        candidate = os.path.join(directory, f"{base} ({n}){ext}")
        n += 1
    return candidate


def _record_download(url, path):
    """Записать новое скачивание в downloads.json (не роняет само скачивание)."""
    try:
        DownloadManager().record(url, path)
    except Exception:
        log.exception("Failed to record download: %s", path)


def _update_download_state(path, state):
    """Отметить итог скачивания: completed / cancelled / interrupted."""
    try:
        DownloadManager().update(path, state)
    except Exception:
        log.exception("Failed to update download state: %s", path)


def _on_download_state_changed(download, target, state, record=True):
    states = QWebEngineDownloadRequest.DownloadState
    if state in (
        states.DownloadCompleted,
        states.DownloadCancelled,
        states.DownloadInterrupted,
    ):
        _forget_download(download)
    if state == states.DownloadCompleted:
        if record:
            _update_download_state(target, "completed")
            log.info("Download finished: %s", target)
        else:
            log.info("Private download finished")
    elif state == states.DownloadCancelled:
        if record:
            _update_download_state(target, "cancelled")
            log.info("Download cancelled: %s", target)
        else:
            log.info("Private download cancelled")
    elif state == states.DownloadInterrupted:
        if record:
            _update_download_state(target, "interrupted")
            log.error(
                "Download interrupted: %s (%s)",
                target,
                download.interruptReasonString(),
            )
        else:
            log.error("Private download interrupted")


def _on_download_requested(download, record=True):
    """Автоматически сохраняем скачиваемый файл в папку загрузок.

    Без обработчика downloadRequested файлы молча не скачиваются.
    record=False у приватных пространств: файл сохраняется, но в общий
    список /FDL не попадает.
    """
    try:
        directory = _downloads_dir()
        target = _unique_download_name(directory, download.downloadFileName())
        download.setDownloadDirectory(directory)
        download.setDownloadFileName(os.path.basename(target))
        download.stateChanged.connect(
            lambda state, d=download, t=target, r=record: _on_download_state_changed(
                d, t, state, r
            )
        )
        _active_downloads[_download_key(download)] = {
            "download": download,
            "path": target,
            "url": download.url().toString(),
            "private": not record,
        }
        download.accept()
        if record:
            log.info(
                "Download started: %s (%s)",
                target,
                download.url().toString(),
            )
        else:
            # Приватное окно: ни URL, ни имя файла не должны оседать в логе.
            log.info("Private download started")
        if record:
            # Список скачанных файлов (/FDL) ведётся отдельно от лога.
            _record_download(download.url().toString(), target)
    except Exception:
        log.exception("Failed to start download")
        try:
            download.cancel()
        except Exception:
            pass


def _attach_profile_handlers(profile, record_downloads=True):
    """Общие обработчики для любого профиля (общего и приватных)."""
    profile.downloadRequested.connect(
        lambda download, record=record_downloads: _on_download_requested(
            download, record
        )
    )
    # Экономия памяти: словари проверки орфографии и push-сервис
    # терминальному браузеру не нужны.
    for method in ("setSpellCheckEnabled", "setPushServiceEnabled"):
        setter = getattr(profile, method, None)
        if setter is not None:
            try:
                setter(False)
            except (RuntimeError, TypeError):
                pass


def _configure_page_settings(settings):
    """Отключаем ресурсоёмкие и трекинговые возможности."""
    attrs = QWebEngineSettings.WebAttribute
    # True - отключаем, False - включаем.
    disabled = (
        "Accelerated2dCanvasEnabled",
        "WebGLEnabled",
        "DnsPrefetchEnabled",
        "HyperlinkAuditingEnabled",
    )
    for name in disabled:
        attr = getattr(attrs, name, None)
        if attr is not None:
            try:
                settings.setAttribute(attr, False)
            except (RuntimeError, TypeError):
                pass
    # WebRTC не должен раскрывать локальные IP-адреса (mDNS/STUN).
    webrtc = getattr(attrs, "WebRTCPublicInterfacesOnly", None)
    if webrtc is not None:
        try:
            settings.setAttribute(webrtc, True)
        except (RuntimeError, TypeError):
            pass


# ---------- состояние воркспейсов (URL и заголовок) ----------

def _load_workspace_state():
    """Последние URL/заголовки/масштаб/звук воркспейсов с прошлого запуска."""
    try:
        with open(workspaces_state_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    result = {}
    for name, value in data.items():
        if not isinstance(name, str) or not _NAME_RE.match(name):
            continue
        if not isinstance(value, dict):
            continue
        url = value.get("url")
        if not isinstance(url, str):
            continue
        title = value.get("title")
        zoom = value.get("zoom", 100)
        if isinstance(zoom, bool) or not isinstance(zoom, (int, float)):
            zoom = 100
        else:
            try:
                if not math.isfinite(zoom) or zoom <= 0:
                    zoom = 100
            except OverflowError:
                zoom = 100
        result[name] = {
            "url": url,
            "title": title if isinstance(title, str) else "",
            "zoom": zoom,
            "muted": value.get("muted") is True,
        }
    return result


def _write_workspace_state(state):
    path = workspaces_state_path()
    tmp = path.with_name(path.name + ".tmp")
    try:
        ensure_private_dir(os.path.dirname(path))
        # Файл содержит последние URL и заголовки - только для владельца.
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        harden_fd(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        log.warning("Failed to save workspace state", exc_info=True)


def _save_window_state(name, win=None):
    """Запоминает URL, заголовок, масштаб и звук одного воркспейса на диске."""
    if win is not None and getattr(win, "_restoring", False):
        # Окно только что открыто и восстанавливает сохранённое состояние:
        # перезаписывать файл преждевременно (масштаб ставится до URL).
        return
    state = _load_workspace_state()
    if win is not None:
        url = win.current_url()
        zoom = win.zoom_percent()
        muted = win.is_muted()
        # Пустая страница с настройками по умолчанию состояние не хранит;
        # непустой масштаб или звук сохраняются даже на about:blank.
        if (url and url != "about:blank") or zoom != 100 or muted:
            entry = {
                "url": url,
                "title": win.current_title(),
                "zoom": zoom,
                "muted": muted,
            }
            if state.get(name) == entry:
                return
            state[name] = entry
        elif state.pop(name, None) is None:
            return
    elif state.pop(name, None) is None:
        return
    _write_workspace_state(state)


def _forget_window_state(name):
    state = _load_workspace_state()
    if state.pop(name, None) is not None:
        _write_workspace_state(state)


def _url_to_qurl(url):
    return QUrl(normalize_url(url))


def _apply_language(header):
    """Применить Accept-Language ко всем профилям и перезагрузить страницы."""
    header = header or ""
    if _shared_profile is not None:
        _shared_profile.setHttpAcceptLanguage(header)
    for profile in list(_private_profiles):
        try:
            profile.setHttpAcceptLanguage(header)
        except RuntimeError:
            # Профиль мог быть уже удалён вместе с окном
            continue
    for win in list(windows.values()):
        try:
            page = getattr(win, "page", None)
            if page is None:
                continue
            url = page.url()
            if url.isValid() and url.scheme() in ("http", "https"):
                win.reload()
        except RuntimeError:
            continue


def get_shared_profile():
    """Один браузерный профиль на все рабочие пространства.

    Куки, логины и кеш лежат в одной папке, поэтому вход в аккаунт
    делается один раз и действует во всех пространствах. Пространства
    различаются только страницами и историей.
    """
    global _shared_profile
    if _shared_profile is not None:
        return _shared_profile

    path = str(browser_profile_dir())

    # Переезд со старой схемы (отдельный профиль на каждое окно): логины
    # пространства main становятся логинами общего профиля.
    legacy = str(legacy_session_dir("main"))
    if not os.path.exists(path) and os.path.isdir(legacy):
        ensure_private_dir(os.path.dirname(path))
        try:
            os.rename(legacy, path)
        except OSError:
            pass
    ensure_private_dir(path)

    # Родитель - QApplication, чтобы профиль жил дольше любого окна
    # (в Qt страницы должны удаляться раньше своего профиля).
    profile = QWebEngineProfile("default", app)
    lang_header = ProfileStore().accept_language()
    if lang_header:
        profile.setHttpAcceptLanguage(lang_header)
    profile.setCachePath(path)
    profile.setPersistentStoragePath(path)
    _attach_profile_handlers(profile)
    _install_adblock(profile)
    _shared_profile = profile
    return profile


class FryvoPage(QWebEnginePage):
    """Страница воркспейса. Новые окна открываются в том же окне.

    Без переопределения createWindow() Qt по умолчанию возвращает None,
    и ссылки с target="_blank" / window.open() молча ничего не делают.
    """

    def createWindow(self, window_type):
        log.info("New window requested (%s) - opening in the same view", window_type)
        return self


FIND_TIMEOUT_MS = 2000


def _find_on_page(page, text, backward=False, timeout_ms=FIND_TIMEOUT_MS):
    """Вызывает page.findText() и ждёт findTextFinished через QEventLoop.

    Возвращает {"matches": N, "active": M} или None по таймауту.
    """
    flags = (
        QWebEnginePage.FindFlag.FindBackward
        if backward
        else QWebEnginePage.FindFlag(0)
    )
    result = {"done": False, "matches": 0, "active": 0}
    loop = QEventLoop()

    def on_finished(found):
        result["done"] = True
        result["matches"] = found.numberOfMatches()
        result["active"] = found.activeMatch()
        loop.quit()

    page.findTextFinished.connect(on_finished)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)
    try:
        page.findText(text, flags)
        if not result["done"]:
            loop.exec()
    finally:
        timer.stop()
        try:
            page.findTextFinished.disconnect(on_finished)
        except (TypeError, RuntimeError):
            pass
    if not result["done"]:
        return None
    return {
        "matches": int(result["matches"]),
        "active": int(result["active"]),
    }


# Клавиши навигации в окне: последовательность -> имя метода SessionWindow.
NAVIGATION_SHORTCUTS = (
    ("F5", "reload"),
    ("Ctrl+R", "reload"),
    ("Alt+Left", "back"),
    ("Alt+Right", "forward"),
)

AUTOFILL_TIMEOUT_MS = 1500


def _autofill_script(login, password):
    """JavaScript для заполнения формы логина/пароля без отправки."""
    login_json = json.dumps(str(login or ""))
    password_json = json.dumps(str(password or ""))
    return (
        "(function(login, password) {\n"
        "  function visible(el) {\n"
        "    if (!el || el.disabled || el.readOnly) return false;\n"
        "    var style = window.getComputedStyle(el);\n"
        "    return style.display !== 'none' && style.visibility !== 'hidden';\n"
        "  }\n"
        "  function setValue(el, value) {\n"
        "    var proto = el instanceof HTMLTextAreaElement\n"
        "      ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;\n"
        "    var desc = Object.getOwnPropertyDescriptor(proto, 'value');\n"
        "    if (desc && desc.set) { desc.set.call(el, value); }\n"
        "    else { el.value = value; }\n"
        "    el.dispatchEvent(new Event('input', {bubbles: true}));\n"
        "    el.dispatchEvent(new Event('change', {bubbles: true}));\n"
        "  }\n"
        "  var passes = Array.prototype.slice.call(\n"
        "    document.querySelectorAll('input[type=\"password\"]')\n"
        "  ).filter(visible);\n"
        "  if (!passes.length) return {ok: false, user: false, pass: false};\n"
        "  var pass = passes[0];\n"
        "  var scope = pass.form || document;\n"
        "  var inputs = Array.prototype.slice.call(\n"
        "    scope.querySelectorAll('input')\n"
        "  ).filter(function(el) {\n"
        "    if (!visible(el)) return false;\n"
        "    var t = (el.getAttribute('type') || 'text').toLowerCase();\n"
        "    return t === 'text' || t === 'email' || t === 'tel' || t === '';\n"
        "  });\n"
        "  var user = null;\n"
        "  for (var i = 0; i < inputs.length; i++) {\n"
        "    if (inputs[i].compareDocumentPosition(pass) &\n"
        "        Node.DOCUMENT_POSITION_FOLLOWING) { user = inputs[i]; }\n"
        "  }\n"
        "  if (!user && inputs.length) user = inputs[0];\n"
        "  var filledUser = false, filledPass = false;\n"
        "  if (login && user) { setValue(user, login); filledUser = true; }\n"
        "  if (password) { setValue(pass, password); filledPass = true; }\n"
        "  return {ok: true, user: filledUser, pass: filledPass};\n"
        "})(" + login_json + ", " + password_json + ")"
    )


def _autofill_page(page, login, password, timeout_ms=AUTOFILL_TIMEOUT_MS):
    """Заполнить форму на page и дождаться результата (или None)."""
    if page is None:
        return None
    result = {"done": False, "value": None}
    loop = QEventLoop()

    def on_result(value):
        result["done"] = True
        result["value"] = value if isinstance(value, dict) else {}
        loop.quit()

    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    timer.start(timeout_ms)
    try:
        page.runJavaScript(_autofill_script(login, password), on_result)
        if not result["done"]:
            loop.exec()
    finally:
        timer.stop()
    if not result["done"]:
        return None
    value = result["value"] or {}
    return {
        "user": bool(value.get("user")),
        "pass": bool(value.get("pass")),
    }


def _reset_renderer_recovery(win):
    """Сбросить запланированное восстановление после падения renderer."""
    timer = getattr(win, "_renderer_recovery_timer", None)
    if timer is not None:
        try:
            timer.stop()
        except (RuntimeError, AttributeError):
            pass
    win._renderer_crashed = False
    win._renderer_crash_count = 0


class SessionWindow(QMainWindow):
    ZOOM_MIN = 0.25
    ZOOM_MAX = 5.0
    ZOOM_STEP = 1.1
    # В low-RAM режиме даём пользователю короткое окно на переключение
    # workspace, а затем полностью уничтожаем страницу и её renderer.
    UNLOAD_DELAY_MS = 2000

    def __init__(self, name, private=False):
        super().__init__()
        self.name = name
        self.private = private
        # Приватное пространство: разрешения только в памяти этого окна.
        self.permission_overrides = (
            _private_permissions.setdefault(name, {}) if private else {}
        )
        self.setWindowTitle(f"FRYVO - private:{name}" if private else f"FRYVO - {name}")
        self.resize(1024, 768)

        if private:
            # Профиль без имени и без путей: куки, кеш и история живут только
            # в памяти и исчезают вместе с окном. Профиль пользователя
            # (логины) тут не используется; язык страниц применяется.
            self.profile = QWebEngineProfile()
            _private_profiles.add(self.profile)
            # Явно только память: никаких persistent cookies/дискового кеша,
            # даже если Qt когда-нибудь изменит поведение off-the-record.
            try:
                self.profile.setPersistentCookiesPolicy(
                    QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies
                )
                self.profile.setHttpCacheType(
                    QWebEngineProfile.HttpCacheType.MemoryHttpCache
                )
                self.profile.setPersistentPermissionsPolicy(
                    QWebEngineProfile.PersistentPermissionsPolicy.StoreInMemory
                )
            except (RuntimeError, AttributeError):
                pass
            # Приватное пространство не оставляет следов: скачанный файл
            # сохраняется в папку загрузок, но в общий /FDL не пишется.
            _attach_profile_handlers(self.profile, record_downloads=False)
            _install_adblock(self.profile, private=True)
            lang_header = ProfileStore().accept_language()
            if lang_header:
                self.profile.setHttpAcceptLanguage(lang_header)
        else:
            # Общий профиль: логины одни на все рабочие пространства
            self.profile = get_shared_profile()

        # Переход из истории (/F HISTORY GO) не должен создавать дубликат
        # записи в истории - следующий успешный loadFinished пропускаем.
        self._skip_record = False
        # Переходы Back/Forward тоже не плодят записи в истории.
        self._traversal_pending = False
        # Скрытое окно отдаёт память рендерера (LifecycleState.Discarded).
        self._page_discarded = False
        # В low-RAM режиме страница может быть уничтожена целиком.
        self._unloaded = False
        self._unloaded_url = "about:blank"
        self._unloaded_title = ""
        self._unloaded_zoom = 1.0
        self._unloaded_muted = False
        self._closing = False
        # Последняя неудачная загрузка страницы (показывается в /F STATUS).
        self.last_error = ""
        # Последний запрос поиска по странице (для NEXT/PREV)
        self._find_text = ""
        # Восстановление состояния при открытии окна не пишет его обратно.
        self._restoring = False
        # Полный экран: кнопка на странице (YouTube и др.) и клавиша F11
        self._fs_was_full = False
        self.page = None
        self.view = None
        self._unload_timer = QTimer(self)
        self._unload_timer.setSingleShot(True)
        self._unload_timer.timeout.connect(self._unload_page)
        # После падения renderer-процесса страница QtWebEngine остаётся
        # серой. Восстанавливаем её перезагрузкой с нарастающей паузой.
        self._renderer_crashed = False
        self._renderer_crash_count = 0
        self._renderer_recovery_timer = QTimer(self)
        self._renderer_recovery_timer.setSingleShot(True)
        self._renderer_recovery_timer.timeout.connect(self._recover_renderer)

        self._create_page()

        QShortcut(QKeySequence(Qt.Key.Key_F11), self).activated.connect(self.toggle_fullscreen)
        # Масштаб страницы: Ctrl++, Ctrl+-, Ctrl+0
        QShortcut(QKeySequence("Ctrl++"), self).activated.connect(self.zoom_in)
        QShortcut(QKeySequence("Ctrl+="), self).activated.connect(self.zoom_in)
        QShortcut(QKeySequence("Ctrl+-"), self).activated.connect(self.zoom_out)
        QShortcut(QKeySequence("Ctrl+0"), self).activated.connect(self.zoom_reset)
        # Навигация: F5/Ctrl+R — обновить, Alt+Left/Right — назад/вперёд.
        for sequence, handler in NAVIGATION_SHORTCUTS:
            QShortcut(QKeySequence(sequence), self).activated.connect(
                getattr(self, handler)
            )
        # Жёсткая перезагрузка мимо кеша: Ctrl+Shift+R
        QShortcut(QKeySequence("Ctrl+Shift+R"), self).activated.connect(self.hard_reload)
        # Беззвучный режим страницы: Ctrl+M
        QShortcut(QKeySequence("Ctrl+M"), self).activated.connect(self.toggle_mute)

    def _create_page(self):
        """Создать QWebEnginePage и QWebEngineView для окна."""
        self.page = FryvoPage(self.profile, self)
        _configure_page_settings(self.page.settings())
        self.page.featurePermissionRequested.connect(
            self._on_feature_permission_requested
        )
        self.page.urlChanged.connect(self._on_url_changed)
        self.page.titleChanged.connect(self._on_title_changed)
        self.page.loadFinished.connect(self._on_load_finished)
        self.page.renderProcessTerminated.connect(
            self._on_render_process_terminated
        )
        self.page.settings().setAttribute(
            QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True
        )
        self.page.fullScreenRequested.connect(self._on_fullscreen_requested)
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.view.setZoomFactor(self._unloaded_zoom)
        self.page.setAudioMuted(bool(self._unloaded_muted))
        self.setCentralWidget(self.view)
        if self.private:
            self.page.destroyed.connect(self._on_page_destroyed)

    def _on_page_destroyed(self, *_):
        # При выгрузке спящей приватной страницы профиль должен жить дальше:
        # сессия сохраняется до реального закрытия окна.
        if self.private and getattr(self, "_closing", False):
            _release_private_profile(self.profile)

    def _ensure_page(self, restore_url=True):
        """Вернуть уничтоженную low-RAM страницу и восстановить её URL."""
        if not self._unloaded and self.page is not None:
            return
        self._create_page()
        self._unloaded = False
        self._page_discarded = False
        url = self._unloaded_url
        if restore_url and url and url != "about:blank":
            self._restoring = True
            self._skip_record = True
            try:
                self.page.setUrl(_url_to_qurl(url))
                log.info("Restored %s -> %s", self.name, url)
            finally:
                self._restoring = False

    def _unload_page(self):
        """Уничтожить страницу полностью, чтобы завершился renderer.

        В отличие от LifecycleState.Discarded, удаление QWebEnginePage
        освобождает не только DOM, но и базовые страницы renderer-процесса.
        URL/масштаб/звук сохраняются и восстанавливаются при показе окна.
        """
        try:
            if (
                getattr(self, "_unloaded", False)
                or getattr(self, "_closing", False)
                or self.isVisible()
            ):
                return False
        except RuntimeError:
            return False
        page = getattr(self, "page", None)
        view = getattr(self, "view", None)
        if page is None and view is None:
            self._unloaded = True
            return False
        try:
            self._unloaded_url = self.current_url()
            self._unloaded_title = self.current_title()
            if view is not None:
                self._unloaded_zoom = float(view.zoomFactor())
            if page is not None:
                self._unloaded_muted = bool(page.isAudioMuted())
        except (RuntimeError, AttributeError, TypeError, ValueError):
            pass
        if not self.private:
            _save_window_state(self.name, self)
        _reset_renderer_recovery(self)
        self._unloaded = True
        self._page_discarded = False
        self.page = None
        self.view = None
        try:
            self.takeCentralWidget()
        except (AttributeError, RuntimeError):
            pass
        if view is not None:
            try:
                view.deleteLater()
            except RuntimeError:
                pass
        if page is not None:
            try:
                page.deleteLater()
            except RuntimeError:
                pass
        log.info("Unloaded page of workspace %s", self.name)
        return True

    def is_unloaded(self):
        return bool(getattr(self, "_unloaded", False))

    def unload_now(self):
        """Немедленно выгрузить невидимое окно (watchdog / нехватка ОЗУ)."""
        if self.isVisible():
            return False
        timer = getattr(self, "_unload_timer", None)
        if timer is not None:
            try:
                timer.stop()
            except RuntimeError:
                pass
        return self._unload_page()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _on_fullscreen_requested(self, request):
        """Страница просит полный экран (кнопка в плеере) или выход из него (Esc)."""
        request.accept()
        if request.toggleOn():
            self._fs_was_full = self.isFullScreen()
            self.showFullScreen()
        elif not self._fs_was_full:
            self.showNormal()

    def _on_feature_permission_requested(self, origin, feature):
        """Запросы сайтов на геолокацию, камеру, микрофон и т.п.

        По умолчанию запрещаем; пользователь может разрешить конкретному
        origin через /F PERM ALLOW <origin> <feature>. Приватные
        пространства помнят разрешение только до закрытия окна.
        """
        name = getattr(feature, "name", str(feature))
        allowed = _permission_allowed(
            self.name, self.private, origin.toString(), name
        )
        policy = (
            QWebEnginePage.PermissionPolicy.PermissionGrantedByUser
            if allowed
            else QWebEnginePage.PermissionPolicy.PermissionDeniedByUser
        )
        label = feature_label(name) if normalize_feature(name) else name
        if self.private:
            # Не пишем origin приватной страницы в общий лог.
            log.info(
                "Permission %s: %s",
                "granted" if allowed else "denied",
                label,
            )
        else:
            log.info(
                "Permission %s: %s requested by %s",
                "granted" if allowed else "denied",
                label,
                origin.toString(),
            )
        self.page.setFeaturePermission(origin, feature, policy)
        if not allowed:
            log.info(
                "Run /F PERM ALLOW <origin> <feature> to allow this site"
            )

    def current_url(self):
        if self.page is None:
            return self._unloaded_url or "about:blank"
        try:
            return self.page.url().toString() or "about:blank"
        except RuntimeError:
            return self._unloaded_url or "about:blank"

    def current_title(self):
        if self.page is None:
            return self._unloaded_title
        try:
            return self.page.title() or ""
        except RuntimeError:
            return self._unloaded_title

    def _record_visit(self, url):
        """Записать успешный переход в историю воркспейса (не приватного)."""
        if self.private or not url.startswith(("http://", "https://")):
            return
        try:
            HistoryManager().record(self.name, url)
        except Exception:
            log.exception("Failed to record history for %s", self.name)

    def _on_url_changed(self, qurl):
        if self.private:
            return
        _save_window_state(self.name, self)
        url = qurl.toString()
        if self.page.isLoading() or qurl.scheme() not in ("http", "https"):
            return
        # Навигация внутри страницы (history.pushState в SPA) не вызывает
        # loadFinished, но urlChanged при этом приходит с isLoading() == False.
        if self._traversal_pending:
            self._traversal_pending = False
            return
        if not self._skip_record:
            self._record_visit(url)

    def _on_title_changed(self, _title):
        if not self.private:
            _save_window_state(self.name, self)

    def _schedule_renderer_recovery(self):
        """Запланировать Reload с паузой 1, 2, 4, ... до 30 секунд."""
        if getattr(self, "_closing", False) or getattr(self, "_unloaded", False):
            return False
        timer = getattr(self, "_renderer_recovery_timer", None)
        if timer is None:
            return False
        try:
            if timer.isActive():
                return False
        except (RuntimeError, AttributeError):
            return False
        count = int(getattr(self, "_renderer_crash_count", 0)) + 1
        self._renderer_crash_count = count
        delay = min(30, 2 ** min(count - 1, 5))
        try:
            timer.start(int(delay * 1000))
        except (RuntimeError, AttributeError):
            return False
        log.info(
            "Scheduling renderer recovery for %s in %ss (crash #%d)",
            getattr(self, "name", "?"),
            delay,
            count,
        )
        return True

    def _recover_renderer(self):
        """Перезагрузить страницу, если renderer упал и окно всё ещё открыто."""
        if (
            getattr(self, "_closing", False)
            or getattr(self, "_unloaded", False)
            or getattr(self, "page", None) is None
        ):
            return False
        try:
            visible = bool(self.isVisible())
        except (RuntimeError, AttributeError):
            return False
        if not visible:
            # Окно скрыто: не тратим память на фоновую перезагрузку.
            # showEvent запланирует восстановление при показе.
            return False
        self._renderer_crashed = False
        try:
            self.page.triggerAction(QWebEnginePage.WebAction.Reload)
        except (RuntimeError, AttributeError):
            self._renderer_crashed = True
            return False
        log.info(
            "Recovering %s after renderer crash -> %s",
            getattr(self, "name", "?"),
            getattr(self, "last_error", ""),
        )
        return True

    def _on_render_process_terminated(self, status, exit_code):
        normal = getattr(
            QWebEnginePage.RenderProcessTerminationStatus,
            "NormalTerminationStatus",
            None,
        )
        if status == normal and exit_code == 0:
            # Штатное завершение процесса при выходе - не ошибка страницы.
            return
        self.last_error = self.current_url()
        if self.private:
            log.error(
                "Renderer terminated in private workspace (%s, code %s)",
                status,
                exit_code,
            )
        else:
            log.error(
                "Renderer terminated for %s: %s (code %s)",
                self.name,
                status,
                exit_code,
            )
        self._renderer_crashed = True
        # Скрытое окно восстановится в showEvent, видимое - сразу по таймеру.
        try:
            visible = bool(self.isVisible())
        except (RuntimeError, AttributeError):
            visible = False
        if visible:
            self._schedule_renderer_recovery()

    def _on_load_finished(self, ok):
        skip = self._skip_record or self._traversal_pending
        self._skip_record = False
        self._traversal_pending = False
        if ok:
            self.last_error = ""
            self._renderer_crashed = False
            self._renderer_crash_count = 0
            timer = getattr(self, "_renderer_recovery_timer", None)
            if timer is not None:
                try:
                    timer.stop()
                except (RuntimeError, AttributeError):
                    pass
        else:
            self.last_error = self.current_url()
            if self.private:
                log.warning("Load failed in private workspace")
            else:
                log.warning("Load failed: %s", self.last_error)
        if self.private:
            return
        _save_window_state(self.name, self)
        if ok and not skip:
            self._record_visit(self.current_url())

    def navigate(self, url, record=True):
        self._ensure_page(restore_url=False)
        _reset_renderer_recovery(self)
        self._skip_record = not record
        self._traversal_pending = False
        self.last_error = ""
        self._find_text = ""
        self.page.setUrl(_url_to_qurl(url))
        self._grab_focus()

    def _grab_focus(self):
        """Force keyboard/mouse focus onto this window and its web view.

        Window managers often refuse to hand focus to a window that
        appears programmatically (not from a direct user click) - this
        is "focus-stealing prevention". A single activateWindow() call
        right after show() is frequently ignored, so we ask again a
        moment later, after the window manager has actually mapped
        the window.
        """
        self.show()
        if self.view is None:
            self._ensure_page()
        self.raise_()
        self.activateWindow()
        if self.view is not None:
            self.view.setFocus(Qt.FocusReason.OtherFocusReason)
        QTimer.singleShot(150, self._reassert_focus)

    def _reassert_focus(self):
        try:
            self.raise_()
            self.activateWindow()
            if self.view is not None:
                self.view.setFocus(Qt.FocusReason.OtherFocusReason)
        except RuntimeError:
            pass

    def back(self):
        page = getattr(self, "page", None)
        if page is not None and page.history().canGoBack():
            self._traversal_pending = True
            page.triggerAction(QWebEnginePage.WebAction.Back)

    def forward(self):
        page = getattr(self, "page", None)
        if page is not None and page.history().canGoForward():
            self._traversal_pending = True
            page.triggerAction(QWebEnginePage.WebAction.Forward)

    def reload(self):
        _reset_renderer_recovery(self)
        if self.page is not None:
            self.page.triggerAction(QWebEnginePage.WebAction.Reload)

    def hard_reload(self):
        """Перезагрузить страницу мимо кеша (ReloadAndBypassCache).

        Дополнительных объектов/процессов не создаёт: используется
        штатное действие уже существующей QWebEnginePage.
        """
        _reset_renderer_recovery(self)
        self._find_text = ""
        if self.page is not None:
            self.page.triggerAction(
                QWebEnginePage.WebAction.ReloadAndBypassCache
            )

    def stop(self):
        """Остановить загрузку текущей страницы (WebAction.Stop).

        Тоже без новых объектов: просто сигнал существующей странице
        прекратить сетевую загрузку и освободить её буферы.
        """
        if self.page is not None:
            self.page.triggerAction(QWebEnginePage.WebAction.Stop)

    def is_muted(self):
        if self.page is None:
            return bool(getattr(self, "_unloaded_muted", False))
        try:
            return bool(self.page.isAudioMuted())
        except (AttributeError, RuntimeError):
            return False

    def set_muted(self, muted):
        """Включить/выключить звук страницы (флаг на существующей странице)."""
        muted = bool(muted)
        if self.page is None:
            self._unloaded_muted = muted
        else:
            self.page.setAudioMuted(muted)
        if not self.private:
            # mute-состояние переживает перезапуск демона
            _save_window_state(self.name, self)
        return self.is_muted()

    def toggle_mute(self):
        return self.set_muted(not self.is_muted())

    def _zoom_factor(self):
        view = getattr(self, "view", None)
        if view is not None:
            try:
                return float(view.zoomFactor())
            except RuntimeError:
                pass
        return float(getattr(self, "_unloaded_zoom", 1.0))

    def zoom_percent(self):
        return round(self._zoom_factor() * 100)

    def set_zoom_factor(self, factor):
        try:
            factor = float(factor)
        except (TypeError, ValueError):
            factor = 1.0
        if not math.isfinite(factor):
            factor = 1.0
        factor = max(self.ZOOM_MIN, min(self.ZOOM_MAX, factor))
        if self.view is None:
            self._unloaded_zoom = factor
        else:
            self.view.setZoomFactor(factor)
        if not self.private:
            # масштаб пространства переживает перезапуск демона
            _save_window_state(self.name, self)
        return factor

    def zoom_in(self):
        return self.set_zoom_factor(self._zoom_factor() * self.ZOOM_STEP)

    def zoom_out(self):
        return self.set_zoom_factor(self._zoom_factor() / self.ZOOM_STEP)

    def zoom_reset(self):
        return self.set_zoom_factor(1.0)

    def zoom_to_percent(self, percent):
        return self.set_zoom_factor(float(percent) / 100.0)

    def find_text(self, text=None, backward=False):
        """Найти text на странице; без text повторяет прошлый запрос."""
        if text is not None:
            self._find_text = text
        if not self._find_text or self.page is None:
            return None
        return _find_on_page(self.page, self._find_text, backward=backward)

    def clear_find(self):
        self._find_text = ""
        if self.page is None:
            return None
        return _find_on_page(self.page, "")

    def fill_credentials(self, login, password):
        """Заполнить логин/пароль в форме текущей страницы (без submit)."""
        if self.page is None:
            return None
        return _autofill_page(self.page, login, password)

    def _discard_page(self):
        """Спящее окно отдаёт память рендерера.

        QtWebEngine умеет выгрузить страницу (LifecycleState.Discarded);
        при следующем показе окна она автоматически восстанавливается.
        Discarded разрешён только для невидимой страницы, поэтому
        проверяем isVisible() - таймер мог сработать после повторного show().
        """
        try:
            if (
                getattr(self, "_unloaded", False)
                or getattr(self, "_page_discarded", False)
                or self.isVisible()
            ):
                return
        except RuntimeError:
            # Окно уже удалено (например, /fwd после скрытия) - выгружать нечего.
            return
        page = getattr(self, "page", None)
        if page is None:
            return
        states = getattr(QWebEnginePage, "LifecycleState", None)
        if states is None:
            return
        try:
            page.setLifecycleState(states.Discarded)
            self._page_discarded = True
        except (RuntimeError, TypeError):
            pass

    def _activate_page(self):
        if self.page is None:
            return
        if not self._page_discarded:
            return
        self._page_discarded = False
        try:
            self.page.setLifecycleState(QWebEnginePage.LifecycleState.Active)
        except (RuntimeError, TypeError):
            pass

    def sleep(self):
        """Усыпить workspace: скрыть окно и выгрузить страницу.

        Само окно и имя workspace остаются в windows, поэтому /fwl и
        /fwu его видят; при следующем показе страница загрузится заново.
        В low-RAM режиме страница уничтожается сразу, не дожидаясь таймера.
        """
        if self.isVisible():
            self.hide()
        if low_ram_active():
            self._unload_page()
            return self._unloaded
        self._discard_page()
        return self._page_discarded

    def wake(self):
        """Показать окно и вернуть страницу в активное состояние."""
        self._grab_focus()

    def is_sleeping(self):
        """Workspace существует, но окно скрыто/страница выгружена."""
        return (
            bool(getattr(self, "_unloaded", False))
            or self._page_discarded
            or not self.isVisible()
        )

    def showEvent(self, event):
        super().showEvent(event)
        timer = getattr(self, "_unload_timer", None)
        if timer is not None:
            timer.stop()
        self._ensure_page()
        self._activate_page()
        if getattr(self, "_renderer_crashed", False):
            self._schedule_renderer_recovery()

    def hideEvent(self, event):
        super().hideEvent(event)
        # Любое скрытие (крестик, минимизация, /f exit) усыпляет страницу.
        QTimer.singleShot(0, self._discard_page)
        if low_ram_active():
            timer = getattr(self, "_unload_timer", None)
            if timer is not None:
                timer.start(self.UNLOAD_DELAY_MS)

    def _wipe_private_profile(self):
        """Явно стереть cookies/кеш/visited links перед удалением профиля."""
        for call in (
            lambda: self.profile.cookieStore().deleteAllCookies(),
            lambda: self.profile.cookieStore().deleteSessionCookies(),
            self.profile.clearHttpCache,
            self.profile.clearAllVisitedLinks,
        ):
            try:
                call()
            except (RuntimeError, AttributeError):
                pass

    def closeEvent(self, event):
        if self.private:
            # Приватное пространство эфемерно: закрытие окна стирает его
            # куки/кеш и освобождает профиль. Имя остаётся в CLI, а
            # следующее открытие создаст чистый приватный профиль.
            event.accept()
            self._closing = True
            timer = getattr(self, "_unload_timer", None)
            if timer is not None:
                timer.stop()
            windows.pop(self.name, None)
            self._wipe_private_profile()
            if self.page is not None:
                self.page.deleteLater()
            else:
                _release_private_profile(self.profile)
            self.deleteLater()
            log.info("Private workspace closed and wiped")
            return
        # Обычное окно не уничтожаем: workspace остаётся и спит.
        event.ignore()
        self.hide()
        # hide() ещё не обработан до возврата в цикл событий, а Discarded
        # разрешён только для невидимой страницы.
        QTimer.singleShot(0, self._discard_page)


app = QApplication(sys.argv)
# Демон живёт, пока его не закроют командой exit: можно закрыть даже последнее
# рабочее пространство, и браузер не завершится сам.
app.setQuitOnLastWindowClosed(False)
windows = {}

# ---------- low-RAM режим и watchdog памяти ----------

_LOW_RAM_CACHE = None
_memory_guard_timer = None
_last_pressure_log = 0.0
MEMORY_GUARD_MS = 5000
MIN_FREE_BYTES = 64 * 1024 * 1024
FREE_RATIO = 0.10


def low_ram_active():
    """Включён ли low-RAM режим (решение фиксируется при старте демона)."""
    global _LOW_RAM_CACHE
    if _LOW_RAM_CACHE is None:
        try:
            _LOW_RAM_CACHE = low_ram_enabled(ConfigStore())
        except Exception:
            _LOW_RAM_CACHE = False
    return bool(_LOW_RAM_CACHE)


def _unload_sleeping_windows():
    """Немедленно выгрузить все скрытые страницы; вернуть их число."""
    unloaded = 0
    for win in list(windows.values()):
        try:
            if win.isVisible() or win.is_unloaded():
                continue
            if win.unload_now():
                unloaded += 1
        except (RuntimeError, AttributeError):
            continue
    return unloaded


def memory_guard_tick(now=None):
    """При нехватке свободной ОЗУ выгрузить спящие workspace'ы.

    Активное (видимое) окно не трогаем: пользователь может читать страницу,
    а её потеря заметнее, чем кратковременная нехватка памяти. Вызывается
    QTimer'ом только в low-RAM режиме.
    """
    global _last_pressure_log
    if not low_ram_active():
        return 0
    info = system_memory()
    total = info.get("system_total")
    available = info.get("system_available")
    if not isinstance(total, int) or not isinstance(available, int):
        return 0
    if total <= 0:
        return 0
    threshold = max(MIN_FREE_BYTES, int(total * FREE_RATIO))
    if available > threshold:
        return 0
    unloaded = _unload_sleeping_windows()
    if unloaded:
        log.info(
            "Low memory (%d MiB free): unloaded %d sleeping workspace(s)",
            available // (1024 * 1024),
            unloaded,
        )
    else:
        stamp = time.monotonic() if now is None else float(now)
        if stamp - _last_pressure_log >= 60.0:
            _last_pressure_log = stamp
            log.warning(
                "Low memory (%d MiB free): no sleeping workspace left to unload",
                available // (1024 * 1024),
            )
    return unloaded


def create_window(name, private=False, restore=True):
    if name not in windows:
        win = SessionWindow(name, private)
        windows[name] = win
        if not private:
            # Возвращаем состояние воркспейса с прошлого запуска:
            # масштаб и звук - всегда, страница - только если окно
            # открывается не ради прямого перехода (/fg).
            saved = _load_workspace_state().get(name)
            if saved:
                win._restoring = True
                try:
                    zoom = saved.get("zoom")
                    if (
                        isinstance(zoom, (int, float))
                        and not isinstance(zoom, bool)
                        and zoom > 0
                    ):
                        win.set_zoom_factor(float(zoom) / 100.0)
                    if saved.get("muted") is True:
                        win.set_muted(True)
                    if (
                        restore
                        and saved.get("url")
                        and saved["url"] != "about:blank"
                    ):
                        win._skip_record = True
                        win.page.setUrl(_url_to_qurl(saved["url"]))
                        log.info("Restored %s -> %s", name, saved["url"])
                finally:
                    win._restoring = False
    return windows[name]


# Окна создаются по требованию (go / use_session / create_session), поэтому
# любое пространство, в том числе main, можно закрыть.


def handle_ipc_main_thread(request):
    """The real IPC handler. Only ever called on the Qt main thread -
    this is where it's safe to touch windows/profiles/pages."""
    action = request.get("action")
    session = request.get("session", "main")

    if action != "ping":
        log.info("IPC action=%s session=%s", action, session)
        if not isinstance(session, str) or not _NAME_RE.match(session):
            log.warning("Rejected invalid session name: %r", session)
            return {"status": "error", "msg": "Invalid session name"}

    if action == "ping":
        return {"status": "ok"}
    elif action == "create_session":
        private = request.get("private", False)
        if not isinstance(private, bool):
            return {"status": "error", "msg": "private must be a boolean"}
        if session in windows and windows[session].private != private:
            return {
                "status": "error",
                "msg": "Workspace already exists with a different privacy mode",
            }
        # Окно создаётся лениво - при первом use_session/go. Так созданное,
        # но ещё не открытое пространство не держит QWebEnginePage.
        return {"status": "ok"}
    elif action == "use_session":
        # После перезапуска окон нет, а имена сохранены в конфиге CLI -
        # поэтому окно создаётся при переключении, если его ещё нет.
        private = request.get("private", False)
        if not isinstance(private, bool):
            return {"status": "error", "msg": "private must be a boolean"}
        if session in windows and windows[session].private != private:
            return {
                "status": "error",
                "msg": "Workspace already exists with a different privacy mode",
            }
        create_window(session, private=private)._grab_focus()
        return {"status": "ok"}
    elif action == "go":
        private = request.get("private", False)
        if not isinstance(private, bool):
            return {"status": "error", "msg": "private must be a boolean"}
        if session in windows and windows[session].private != private:
            return {
                "status": "error",
                "msg": "Workspace already exists with a different privacy mode",
            }
        win = create_window(session, private=private, restore=False)
        win.navigate(
            request.get("url", "about:blank"),
            record=bool(request.get("record", True)),
        )
        return {"status": "ok"}
    elif action == "back":
        if session in windows:
            windows[session].back()
        return {"status": "ok"}
    elif action == "forward":
        if session in windows:
            windows[session].forward()
        return {"status": "ok"}
    elif action == "reload":
        if session in windows:
            windows[session].reload()
        return {"status": "ok"}
    elif action == "hard_reload":
        if session in windows:
            windows[session].hard_reload()
        return {"status": "ok"}
    elif action == "stop":
        if session in windows:
            windows[session].stop()
        return {"status": "ok"}
    elif action == "mute":
        if session not in windows:
            return {
                "status": "error",
                "msg": f"No open window for workspace '{session}'",
            }
        win = windows[session]
        if "muted" in request and request.get("muted") is not None:
            if not isinstance(request["muted"], bool):
                return {"status": "error", "msg": "muted must be a boolean"}
            muted = win.set_muted(request["muted"])
        else:
            mode = request.get("mode", "toggle")
            if not isinstance(mode, str):
                return {"status": "error", "msg": "mode must be a string"}
            mode = mode.strip().lower()
            if mode in ("", "toggle"):
                muted = win.toggle_mute()
            elif mode in ("on", "true", "mute", "1"):
                muted = win.set_muted(True)
            elif mode in ("off", "false", "unmute", "0"):
                muted = win.set_muted(False)
            else:
                return {"status": "error", "msg": f"Unknown mute mode: {mode}"}
        return {"status": "ok", "muted": bool(muted)}
    elif action == "find":
        if session not in windows:
            return {
                "status": "error",
                "msg": f"No open window for workspace '{session}'",
            }
        win = windows[session]
        if request.get("clear"):
            res = win.clear_find()
            if res is None:
                return {"status": "error", "msg": "Find request timed out"}
            return {"status": "ok", "matches": 0, "active": 0}
        if request.get("next") or request.get("prev"):
            if not win._find_text:
                return {"status": "error", "msg": "No active search"}
            res = win.find_text(backward=bool(request.get("prev")))
        else:
            text = request.get("text")
            if text is None:
                text = request.get("query")
            if not isinstance(text, str) or not text:
                return {"status": "error", "msg": "Missing search text"}
            res = win.find_text(text)
        if res is None:
            return {"status": "error", "msg": "Find request timed out"}
        return {"status": "ok", "matches": res["matches"], "active": res["active"]}
    elif action == "zoom":
        if session not in windows:
            return {
                "status": "error",
                "msg": f"No open window for workspace '{session}'",
            }
        win = windows[session]
        if "percent" in request and request.get("percent") is not None:
            mode = "percent"
        else:
            mode = request.get("mode", request.get("zoom"))
        if mode == "in":
            factor = win.zoom_in()
        elif mode == "out":
            factor = win.zoom_out()
        elif mode == "reset":
            factor = win.zoom_reset()
        elif mode == "percent":
            try:
                percent = float(request.get("percent"))
            except (TypeError, ValueError):
                return {"status": "error", "msg": "Invalid zoom percent"}
            factor = win.zoom_to_percent(percent)
        else:
            return {"status": "error", "msg": f"Unknown zoom mode: {mode}"}
        return {
            "status": "ok",
            "factor": factor,
            "percent": round(factor * 100),
        }
    elif action == "autofill":
        if session not in windows:
            return {
                "status": "error",
                "msg": f"No open window for workspace '{session}'",
            }
        login = request.get("login", "")
        password = request.get("password", "")
        if not isinstance(login, str) or not isinstance(password, str):
            return {"status": "error", "msg": "login and password must be strings"}
        if len(login) > 1024 or len(password) > 4096:
            return {"status": "error", "msg": "credentials are too long"}
        win = windows[session]
        res = win.fill_credentials(login, password)
        if res is None:
            return {"status": "error", "msg": "Fill request timed out or no page"}
        return {"status": "ok", **res}
    elif action == "sleep_session":
        # Закрыть окно workspace, не удаляя сам workspace: он остаётся
        # в списке, состоянии и (для приватного) в памяти до /f exit.
        win = windows.get(session)
        if win is not None:
            try:
                win.sleep()
            except RuntimeError:
                pass
        return {"status": "ok"}
    elif action == "close_session":
        if session in windows:
            win = windows[session]
            if win.private:
                # Для приватного пространства важен closeEvent: он снимает
                # окно со страницей и стирает профиль. deleteLater() без
                # closeEvent оставлял профиль живым до отложенного удаления.
                win.close()
            else:
                win.hide()
                win.deleteLater()
            windows.pop(session, None)
            if getattr(win, "private", False):
                # Приватные разрешения не переживают закрытие сессии.
                _private_permissions.pop(session, None)
        _forget_window_state(session)
        return {"status": "ok"}
    elif action == "adblock":
        enabled = request.get("enabled")
        if not isinstance(enabled, bool):
            return {"status": "error", "msg": "enabled must be a boolean"}
        adblock.set_enabled(enabled)
        log.info("Ad block enabled=%s", enabled)
        return {"status": "ok", **adblock.status()}
    elif action == "adblock_status":
        return {"status": "ok", **adblock.status()}
    elif action == "adblock_reload":
        status = adblock.reload_rules()
        log.info("Ad block rules reloaded: %s", status.get("rules"))
        return {"status": "ok", **status}
    elif action == "set_permission":
        private = request.get("private", False)
        if not isinstance(private, bool):
            return {"status": "error", "msg": "private must be a boolean"}
        allowed = request.get("allowed")
        if not isinstance(allowed, bool):
            return {"status": "error", "msg": "allowed must be a boolean"}
        origin, feature, error = _set_permission(
            session,
            private,
            request.get("origin"),
            request.get("feature"),
            allowed,
        )
        if error:
            return {"status": "error", "msg": error}
        if not private:
            # Обновить уже открытые страницы: следующий запрос должен
            # получить новое решение без перезапуска демона.
            log.info(
                "Permission changed: %s %s=%s",
                feature_label(feature),
                origin,
                "allow" if allowed else "deny",
            )
        return {
            "status": "ok",
            "origin": origin,
            "feature": feature_label(feature),
            "allowed": allowed,
            "private": private,
        }
    elif action == "list_permissions":
        private = request.get("private", False)
        if not isinstance(private, bool):
            return {"status": "error", "msg": "private must be a boolean"}
        return {
            "status": "ok",
            "permissions": _permission_entries(private=private, session=session),
        }
    elif action == "clear_permissions":
        private = request.get("private", False)
        if not isinstance(private, bool):
            return {"status": "error", "msg": "private must be a boolean"}
        origin = request.get("origin")
        if private:
            overrides = _private_permissions.get(session, {})
            if origin is not None:
                clean_origin = normalize_origin(origin)
                if clean_origin is None:
                    return {"status": "error", "msg": "invalid origin"}
                removed = sum(
                    1
                    for (o, _f) in overrides
                    if o == clean_origin
                )
                for key in [
                    key for key in overrides if key[0] == clean_origin
                ]:
                    overrides.pop(key, None)
            else:
                removed = len(overrides)
                overrides.clear()
            win = windows.get(session)
            if win is not None and private:
                win.permission_overrides = overrides
        else:
            try:
                removed = _get_permission_store().clear(origin)
            except ValueError as exc:
                return {"status": "error", "msg": str(exc)}
        return {"status": "ok", "removed": removed}
    elif action == "get_sessions_info":
        info = []
        seen = set()
        for name, win in windows.items():
            url = win.current_url()
            if not url or url == "about:blank":
                url = "New Tab"
            info.append(
                {
                    "name": name,
                    "url": url,
                    "title": win.current_title(),
                    "zoom": win.zoom_percent(),
                    "muted": win.is_muted(),
                    "error": getattr(win, "last_error", ""),
                    "sleeping": win.is_sleeping(),
                    "has_window": True,
                }
            )
            seen.add(name)
        # Воркспейсы, окна которых ещё не открывались в этом запуске,
        # показываем по сохранённому состоянию с диска.
        for name, saved in _load_workspace_state().items():
            if name in seen or not _NAME_RE.match(name):
                continue
            url = saved.get("url")
            if not isinstance(url, str) or url in ("", "about:blank"):
                url = "New Tab"
            zoom = saved.get("zoom", 100)
            if (
                not isinstance(zoom, (int, float))
                or isinstance(zoom, bool)
                or zoom <= 0
            ):
                zoom = 100
            info.append(
                {
                    "name": name,
                    "url": url,
                    "title": saved.get("title", ""),
                    "zoom": round(zoom),
                    "muted": saved.get("muted") is True,
                    "error": "",
                    "sleeping": True,
                    "has_window": False,
                }
            )
        return {"status": "ok", "sessions": info, "adblock": adblock.status()}
    elif action == "set_language":
        if "accept_language" in request:
            header = request.get("accept_language") or ""
            if not isinstance(header, str):
                return {"status": "error", "msg": "accept_language must be a string"}
        elif request.get("lang"):
            lang = request["lang"]
            if not isinstance(lang, str):
                return {"status": "error", "msg": "lang must be a string"}
            if lang.strip().lower() in ("auto", "default", "off"):
                # Прямой IPC-запрос без CLI: сброс на язык системы.
                header = ""
            else:
                try:
                    header = build_accept_language(normalize_lang(lang))
                except (ValueError, AttributeError) as e:
                    return {"status": "error", "msg": str(e)}
        else:
            header = ProfileStore().accept_language() or ""
        _apply_language(header)
        return {"status": "ok"}
    elif action == "cancel_download":
        path = request.get("path")
        url = request.get("url")
        if path is not None and not isinstance(path, str):
            return {"status": "error", "msg": "path must be a string"}
        if url is not None and not isinstance(url, str):
            return {"status": "error", "msg": "url must be a string"}
        if not path and not url:
            return {"status": "error", "msg": "path or url is required"}
        canceled = _cancel_active_download(
            path=path or None, url=url or None
        )
        return {"status": "ok", "canceled": bool(canceled)}
    elif action == "clear_cache":
        profiles = _all_profiles()
        cleared = 0
        for profile in profiles:
            try:
                profile.clearHttpCache()
                cleared += 1
            except (RuntimeError, AttributeError):
                continue
        return {"status": "ok", "profiles": cleared}
    elif action == "clear_cookies":
        origin = request.get("origin")
        if origin is not None:
            clean = normalize_origin(origin)
            if clean is None:
                return {"status": "error", "msg": "invalid origin"}
            script = _clear_cookie_script(clean)
            pages = 0
            for win in _windows_for_origin(clean):
                try:
                    if getattr(win, "page", None) is not None:
                        win.page.runJavaScript(script)
                        pages += 1
                except (RuntimeError, AttributeError):
                    continue
            return {
                "status": "ok",
                "origin": clean,
                "pages": pages,
                "http_only_note": True,
            }
        profiles = _all_profiles()
        cleared = 0
        for profile in profiles:
            try:
                store = profile.cookieStore()
                if store is not None:
                    store.deleteAllCookies()
                    store.deleteSessionCookies()
                    cleared += 1
            except (RuntimeError, AttributeError):
                continue
        return {"status": "ok", "profiles": cleared}
    elif action == "clear_site_data":
        origin = request.get("origin")
        clean = normalize_origin(origin)
        if clean is None:
            return {"status": "error", "msg": "invalid origin"}
        script = _clear_site_script(clean)
        pages = 0
        for win in _windows_for_origin(clean):
            try:
                if getattr(win, "page", None) is not None:
                    win.page.runJavaScript(script)
                    pages += 1
            except (RuntimeError, AttributeError):
                continue
        return {"status": "ok", "origin": clean, "pages": pages}
    elif action == "clear_logins":
        # Выход из всех аккаунтов: куки, кеш, visited links и локальные
        # хранилища сайтов (localStorage/IndexedDB/Service Worker).
        profile = get_shared_profile()
        try:
            profile.cookieStore().deleteAllCookies()
            profile.cookieStore().deleteSessionCookies()
        except (RuntimeError, AttributeError):
            pass
        profile.clearHttpCache()
        profile.clearAllVisitedLinks()
        storage_root = Path(browser_profile_dir())
        for name in (
            "Local Storage",
            "Session Storage",
            "IndexedDB",
            "Service Worker",
            "databases",
            "WebStorage",
            "Shared Dictionary",
            "File System",
        ):
            try:
                shutil.rmtree(storage_root / name, ignore_errors=True)
            except OSError:
                pass
        # Заодно чистим localStorage/sessionStorage в уже открытых страницах.
        for win in list(windows.values()):
            if getattr(win, "private", False):
                continue
            try:
                win.page.runJavaScript(
                    "try{localStorage.clear();sessionStorage.clear();}catch(e){}"
                )
            except Exception:
                pass
        return {"status": "ok"}
    elif action == "exit":
        log.info("Exit requested, closing %d window(s)", len(windows))
        for win in list(windows.values()):
            win._closing = True
            win.hide()
            win.deleteLater()
        windows.clear()
        # We ARE on the main thread here (dispatched via IPCBridge below),
        # so it's safe to quit directly.
        app.quit()
        return {"status": "ok"}

    log.warning("Unknown IPC action: %r", action)
    return {"status": "error", "msg": "Unknown action"}


class IPCBridge(QObject):
    """Marshals IPC requests from the background socket thread (see
    fryvo.core.ipc.start_ipc_server) onto the Qt main thread.

    Qt/QtWebEngine objects are NOT thread-safe - windows, profiles and
    pages must only be created/touched on the thread running app.exec().
    This bridge lives on the main thread; emitting its signal from any
    other thread queues the call onto the main thread's event loop.
    """

    _request_ready = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        # Explicit QueuedConnection: guarantees _on_request runs on this
        # QObject's own thread (the main thread), never on the caller's.
        self._request_ready.connect(self._on_request, Qt.ConnectionType.QueuedConnection)

    def _on_request(self, job):
        request = job.get("request")
        action = request.get("action") if isinstance(request, dict) else None
        session = request.get("session") if isinstance(request, dict) else None
        try:
            job["result"] = handle_ipc_main_thread(job["request"])
        except Exception as e:
            # Не логируем целиком request: в нём могут быть личные данные.
            log.exception(
                "IPC request failed (action=%s session=%s)", action, session
            )
            job["result"] = {"status": "error", "msg": str(e)}
        finally:
            job["event"].set()

    def dispatch(self, request, timeout=5.0):
        """Called from the IPC background thread. Blocks until the main
        thread has processed the request, then returns its result."""
        job = {"request": request, "event": threading.Event(), "result": None}
        self._request_ready.emit(job)
        if not job["event"].wait(timeout=timeout):
            return {"status": "error", "msg": "Timed out waiting for browser main thread"}
        return job["result"]


bridge = IPCBridge()


def handle_ipc(request):
    """Entry point passed to start_ipc_server - runs on the IPC thread."""
    return bridge.dispatch(request)


def main():
    global _LOW_RAM_CACHE, _memory_guard_timer
    lock = FileLock(daemon_lock_path())
    try:
        lock.acquire(blocking=False)
    except LockHeldError:
        setup_logging()
        log.error(
            "Another FRYVO daemon is already running (lock: %s)", lock.path
        )
        sys.exit(1)
    try:
        setup_logging()
        config = ConfigStore()
        try:
            adblock.set_enabled(enabled_from_config(config))
        except Exception:
            log.exception("Failed to load ad block setting")
        try:
            _LOW_RAM_CACHE = low_ram_enabled(config)
        except Exception:
            _LOW_RAM_CACHE = False
        log.info("Low-RAM mode: %s", "on" if _LOW_RAM_CACHE else "off")
        if _LOW_RAM_CACHE:
            _memory_guard_timer = QTimer()
            _memory_guard_timer.timeout.connect(memory_guard_tick)
            _memory_guard_timer.start(MEMORY_GUARD_MS)
        try:
            start_ipc_server(handle_ipc)
            code = app.exec()
        except Exception:
            log.exception("Daemon crashed")
            raise
        log.info("Daemon exited with code %s", code)
    finally:
        lock.release()
    sys.exit(code)


if __name__ == "__main__":
    main()
