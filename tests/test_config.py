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

import json
import os

from fryvo.core.config import ConfigStore


def test_missing_file_gives_empty_config(tmp_path):
    store = ConfigStore(str(tmp_path / "config.json"))
    assert store.data == {}


def test_corrupted_file_gives_empty_config(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{broken", encoding="utf-8")
    assert ConfigStore(str(path)).data == {}


def test_non_dict_json_gives_empty_config(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")
    assert ConfigStore(str(path)).data == {}


def test_unreadable_path_gives_empty_config(tmp_path):
    # родитель - обычный файл: open() даёт NotADirectoryError (это OSError)
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    store = ConfigStore(str(blocker / "config.json"))
    assert store.data == {}


def test_save_creates_dirs_and_roundtrips_unicode(tmp_path):
    path = tmp_path / "a" / "b" / "config.json"
    store = ConfigStore(str(path))
    store.data["sessions"] = ["main", "учёба"]
    store.save()

    assert json.loads(path.read_text(encoding="utf-8"))["sessions"] == ["main", "учёба"]
    assert not (tmp_path / "a" / "b" / "config.json.tmp").exists()
    assert ConfigStore(str(path)).data["sessions"] == ["main", "учёба"]
    assert (os.stat(path).st_mode & 0o777) == 0o600


def test_save_failure_does_not_raise(tmp_path):
    # путь, по которому нельзя создать файл: родитель - обычный файл
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    store = ConfigStore(str(blocker / "config.json"))
    store.data["x"] = 1
    store.save()  # не должно бросать исключение


def test_reload_sees_changes_from_another_instance(tmp_path):
    path = tmp_path / "config.json"
    first = ConfigStore(str(path))
    second = ConfigStore(str(path))

    first.data["alpha"] = 1
    first.save()
    assert "alpha" not in second.data
    second.reload()
    assert second.data["alpha"] == 1


def test_transactions_from_two_instances_do_not_clobber(tmp_path):
    path = tmp_path / "config.json"
    first = ConfigStore(str(path))
    second = ConfigStore(str(path))

    with first.transaction():
        first.data["sessions"] = ["main", "work"]
    # второй экземпляр всё ещё со старым data={}
    assert second.data == {}
    with second.transaction():
        second.data["engines"] = {"current": "ddg"}

    saved = ConfigStore(str(path)).data
    assert saved["sessions"] == ["main", "work"]
    assert saved["engines"] == {"current": "ddg"}


def test_transaction_does_not_save_on_exception(tmp_path):
    path = tmp_path / "config.json"
    store = ConfigStore(str(path))
    try:
        with store.transaction():
            store.data["x"] = 1
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert ConfigStore(str(path)).data == {}


def test_existing_tmp_and_dir_permissions_are_hardened(tmp_path):
    """Старый .tmp с 0644 и каталог 0755 не должны ослаблять приватность."""
    folder = tmp_path / "cfg"
    folder.mkdir()
    os.chmod(folder, 0o755)
    tmp = folder / "config.json.tmp"
    tmp.write_text("{}", encoding="utf-8")
    os.chmod(tmp, 0o644)

    store = ConfigStore(str(folder / "config.json"))
    store.data["x"] = 1
    store.save()

    assert (os.stat(folder).st_mode & 0o777) == 0o700
    assert (os.stat(folder / "config.json").st_mode & 0o777) == 0o600
