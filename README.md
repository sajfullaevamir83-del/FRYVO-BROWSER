# FRYVO Browser — Terminal Edition

Терминальный браузер: страницы открываются в настоящем окне на QtWebEngine
(Chromium), а управление идёт командами из терминала — в стиле vim
(`/fg example.com`, `/fbb`, `/f3b`, `/fes ddg`).

```
╭──────────────────────────────────────────────────────────────╮
│                         FRYVO                                │
│                  Terminal Web Browser                        │
╰──────────────────────────────────────────────────────────────╯

fryvo[main]> /fg wikipedia.org
fryvo[main]> /fs как работает dns
fryvo[main]> /fbb
```

## Возможности

- **Рабочие пространства** — именованные окна браузера со своей страницей и
  историей; общий профиль (куки и логины действуют во всех пространствах),
  активное пространство показано в приглашении.
- **Приватные пространства** — отдельные куки, без истории, всё стирается
  при выходе из FRYVO.
- **Поиск** — встроенные движки (google, duckduckgo, bing, yandex), короткие
  алиасы (`ddg`, `g`, `b`, `y`), свои движки через `/F ENGINE ADD` (можно
  переопределить и встроенный), удаление движков (включая встроенные) и режим
  поиска `/FS`. Имена-алиасы зарезервированы.
- **История** — по каждому пространству, список, переход, удаление записи,
  очистка.
- **Закладки** — общий для всех пространств нумерованный список в
  `bookmarks.json`: добавление с названием, список, переход, удаление и
  очистка. Хранятся и читаются только CLI, демон и QtWebEngine о них не
  знают — нулевой расход ОЗУ браузером.
- **Профиль** — имя и язык страниц (`Accept-Language`), выход из всех
  аккаунтов. Смена языка применяется сразу, без перезапуска: общий и
  приватные профили обновляются, открытые страницы перезагружаются.
- **Командный язык в стиле vim** — цепочки коротких команд, повторы числом,
  автодополнение из истории, подсветка ввода и справки.
- **Tab-автодополнение** — команды и группы (`/fg`, `/fes`, …), полные слова,
  имена рабочих пространств (включая приватные), движки и их алиасы, а также
  URL из истории текущего пространства (свежие сверху). Меню открывается
  только по Tab, без подсказок во время набора.
- **Поиск по странице** — `/F FIND <текст>` (`/fn <текст>`), переходы
  `next`/`prev` и `clear`; CLI показывает `Match N of M` или `Not found`.
- **Масштаб** — `/F ZOOM IN|OUT|RESET|<N>` (`/fz …`) и клавиши `Ctrl++`,
  `Ctrl+-`, `Ctrl+0`; шаг ×1.1, предел 25–500%. Текущий масштаб виден в `/fi`.
- **Звук страницы** — `/F MUTE [ON|OFF|TOGGLE]` и `Ctrl+M`: беззвучный
  режим включается флагом `audioMuted` на уже открытой странице, без
  новых объектов и процессов; в `/fi` видно `Audio: muted`.
- **Остановка и жёсткая перезагрузка** — `/F STOP` (`/ft`) прекращает
  загрузку страницы, `/F RELOAD HARD`, `/F HARDReload` (`/fu`) и
  `Ctrl+Shift+R` перезагружают её мимо кеша. Используются штатные `WebAction`
  уже существующей страницы — новые окна и процессы рендеринга не создаются.
- **Полноэкранный режим** — F11 и кнопка плеера на страницах.
- **Экономия ОЗУ** — один процесс рендеринга на все воркспейсы, отключены
  GPU/WebGL, проверка орфографии и фоновые сервисы Chromium; скрытое окно
  выгружает страницу (`LifecycleState.Discarded`) и восстанавливает её при
  показе. С `Ctrl+C` выходит только терминал, демон продолжает работать;
  всё закрывает `/F EXIT`.

## Требования

- Linux с графической сессией (X11 или Wayland) — демон общается с CLI через
  Unix-сокет;
- Python 3.10+;
- PyQt6, PyQt6-WebEngine, prompt_toolkit (ставятся автоматически).

## Установка и запуск

```bash
git clone <адрес-репозитория> FRYVO-BROWSER
cd FRYVO-BROWSER
./run.sh
```

`run.sh` при первом запуске создаст `venv` в папке проекта и установит
зависимости из `requirements.txt`. Запускать можно из любой директории:
`bash /путь/FRYVO-BROWSER/run.sh`.

Вручную:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=. python3 -m fryvo.cli
```

## Быстрый старт

| Команда | Что делает |
| --- | --- |
| `example.com` | открыть адрес (URL распознаётся автоматически; обычный текст не ищется — используйте `/fs`) |
| `/fg example.com` | перейти по адресу (`/F GO`) |
| `/fs запрос` | поиск текущим движком; `/fs` без запроса — режим поиска |
| `/fb`, `/ff`, `/fr` | назад, вперёд, обновить |
| `/ft`, `/fu`, `/f reload hard` | остановить загрузку; обновить мимо кеша (также `Ctrl+Shift+R`) |
| `/fbb`, `/f3b`, `/fbr` | цепочки: назад дважды, назад 3 раза, назад и обновить |
| `/fn текст`, `/f find текст` | найти текст на странице |
| `/fn next`, `/fn prev`, `/fn clear` | следующий/предыдущий матч, сбросить подсветку |
| `/fz in`, `/fz out`, `/fz reset`, `/fz 150` | масштаб страницы (25–500%); также `Ctrl++`, `Ctrl+-`, `Ctrl+0` |
| `/fm on`, `/fm off`, `/fm` | звук страницы: выключить, включить, переключить (также `Ctrl+M`) |
| `/fwc study` | создать пространство `study` (`/F WORKSPACE CREATE`) |
| `/fwp` | создать приватное пространство |
| `/fwl`, `/fwu study`, `/fwd study` | список, переход, закрытие пространства |
| `/fyl`, `/fyg 3`, `/fyd 3`, `/fyc` | история: список, открыть №3, удалить №3, очистить |
| `/fka example.com Example` | добавить закладку (`/F BOOKMARK ADD`) |
| `/fkl`, `/fkg 1`, `/fkd 1`, `/fkc` | закладки: список, открыть №1, удалить №1, очистить |
| `/fes ddg` | выбрать движок (`/F ENGINE SET`) |
| `/fea name https://…?q={q}` | добавить свой движок |
| `/fp` | профиль: имя, язык, выход из аккаунтов |
| `/fi` | статус: пространство, URL, движок, масштаб |
| `/fh` | полная справка |
| `/fx` | выход |

Tab дополняет команды и их аргументы (пространства, движки, URL из истории).
Полная справка со всеми формами команд — `/fh` внутри FRYVO.

## Где хранятся данные

Все данные лежат в домашней папке и не попадают в git (пути можно переопределить
через `XDG_*_HOME`):

| Что | Где |
| --- | --- |
| Настройки (пространства, движки) | `~/.config/fryvo/config.json` |
| Профиль пользователя (имя, язык) | `~/.config/fryvo/profile.json` |
| История переходов | `~/.local/share/fryvo/profiles/default/history.json` |
| Закладки | `~/.local/share/fryvo/profiles/default/bookmarks.json` |
| Куки, кеш, профиль Qt | `~/.local/state/fryvo/profiles/default/` |
| Сокет, логи, история ввода | `~/.local/state/fryvo/` |

## Архитектура

```
терминал (fryvo.cli)
  │  CommandParser, SessionManager, HistoryManager, ...
  │  JSON-запросы через Unix-сокет ~/.local/state/fryvo/fryvo.sock
  ▼
демон (fryvo.browser_manager, PyQt6 + QtWebEngine)
  │  IPCBridge переносит вызовы в главный поток Qt
  ▼
окна SessionWindow (по одному на рабочее пространство)
```

- `fryvo/cli.py` — точка входа CLI, запуск/проверка демона, ввод.
- `fryvo/browser_manager.py` — Qt-демон: окна, профили, навигация, IPC.
- `fryvo/core/command_parser.py` — выполнение команд.
- `fryvo/core/cmdparse.py` — vim-подобный разбор строк (`/f3b` → `back ×3`).
- `fryvo/core/completion.py` — чистое Tab-автодополнение (`complete(line, cursor, ctx)`).
- `fryvo/core/inputline.py` — подсветка ввода, подсказки и меню дополнения (prompt_toolkit).
- `fryvo/core/ipc.py` — Unix-сокет между CLI и демоном.
- `fryvo/core/session_manager.py` — рабочие пространства.
- `fryvo/core/url_detect.py` — распознавание и нормализация URL.
- `fryvo/core/lock.py` — файловые блокировки (flock) для демона и конфига.
- `fryvo/core/search_engines.py`, `history_manager.py`, `bookmarks.py`,
  `profile.py`, `config.py`, `paths.py`, `colors.py` — поиск, история,
  закладки, профиль, настройки, пути, оформление.

## Если что-то не запускается

Посмотрите лог демона: `~/.local/state/fryvo/daemon.log`. CLI при неудачном
старте сам печатает последние строки оттуда. Частая причина на гибридной
графике — проблемы GPU-драйверов; `cli.py` уже запускает QtWebEngine с
программным рендерингом.

Устаревший сокет после аварийного завершения демона можно удалить:
`rm ~/.local/state/fryvo/fryvo.sock` (CLI делает это и сам при следующем
запуске).

## Разработка

```bash
./venv/bin/pip install pytest
./venv/bin/python -m pytest
```

Qt-логика (поиск по странице, масштаб, закладки, звук, STOP, жёсткая
перезагрузка и расход ОЗУ) дополнительно проверяется offscreen-скриптами
без реального дисплея:

```bash
QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
  ./venv/bin/python tests/offscreen_find.py
QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
  ./venv/bin/python tests/offscreen_zoom.py
QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu --no-sandbox" \
  ./venv/bin/python tests/offscreen_features.py
```

`offscreen_features.py` поднимает локальный HTTP-сервер и проверяет всю
цепочку CLI → IPC → окно: закладки (`/fka`, `/fkl`, `/fkg`, `/fkd`, `/fkc`),
звук (`/fm on|off|toggle`, `/fi`), `/ft` на реальной медленной загрузке,
`/f reload hard` (сервер получает запрос с `no-cache` и новую версию
страницы) и что число окон/процессов `QtWebEngineProcess` не растёт, а RSS
демона остаётся в пределах нескольких МиБ.

Заголовки лицензии GPL v3 расставляются скриптом `add_license_header.py`.

## License

Copyright (C) 2026 FRYVONYX

FRYVO-BROWSER is free software licensed under the
GNU General Public License v3.0. Any derivative work must keep the
same license and preserve the original author's copyright notice.
See the [LICENSE](LICENSE) file.
