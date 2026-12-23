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

import os

import pytest

from fryvo.core import command_parser as cp_module
from fryvo.core.command_parser import CommandParser
from fryvo.core.config import ConfigStore
from fryvo.core.permissions import (
    PermissionStore,
    normalize_feature,
    normalize_origin,
)


def test_origin_normalization():
    assert normalize_origin("Example.COM/path?x=1") == "https://example.com"
    assert normalize_origin("http://example.com:80/a") == "http://example.com"
    assert normalize_origin("https://example.com:8443/a") == (
        "https://example.com:8443"
    )
    assert normalize_origin("https://EXAMPLE.com:443") == "https://example.com"
    assert normalize_origin("file:///etc/passwd") is None
    assert normalize_origin("") is None
    assert normalize_origin(None) is None


def test_feature_aliases():
    assert normalize_feature("camera") == "MediaVideoCapture"
    assert normalize_feature("mic") == "MediaAudioCapture"
    assert normalize_feature("MediaVideoCapture") == "MediaVideoCapture"
    assert normalize_feature("bogus") is None
    assert normalize_feature(None) is None


def test_store_set_decision_clear_and_persist(tmp_path):
    path = tmp_path / "permissions.json"
    store = PermissionStore(path)
    assert store.decision("https://a.example", "camera") is None
    assert store.set("https://a.example/path", "camera", True) == (
        "https://a.example",
        "MediaVideoCapture",
    )
    assert store.decision("https://a.example/other", "media-video") is True
    assert PermissionStore(path).decision("https://a.example", "camera") is True
    assert store.set("https://a.example", "camera", False) == (
        "https://a.example",
        "MediaVideoCapture",
    )
    assert store.decision("https://a.example", "camera") is False
    assert (path.stat().st_mode & 0o777) == 0o600

    store.set("https://b.example", "mic", True)
    assert store.clear("https://a.example") == 1
    assert store.decision("https://a.example", "camera") is None
    assert store.decision("https://b.example", "media-audio") is True
    assert store.clear() == 1
    assert store.entries() == {}

    with pytest.raises(ValueError):
        store.set("file:///x", "camera", True)
    with pytest.raises(ValueError):
        store.set("https://a.example", "bogus", True)


def test_corrupt_and_bad_shapes(tmp_path):
    path = tmp_path / "permissions.json"
    path.write_text("{bad", encoding="utf-8")
    assert PermissionStore(path).entries() == {}
    path.write_text(
        '{"https://ok.example": {"camera": true, "bad": true},'
        ' "file:///x": {"camera": true}}',
        encoding="utf-8",
    )
    assert PermissionStore(path).entries() == {
        "https://ok.example": {"MediaVideoCapture": True}
    }


class FakeTerm:
    def __init__(self):
        self.lines = []
        self.answers = []

    def print(self, text):
        self.lines.append(text)

    def print_raw(self, text):
        self.lines.append(text)

    def confirm(self, question):
        return True if not self.answers else self.answers.pop(0)

    def output(self):
        return "\n".join(self.lines)


class FakeSessions:
    def __init__(self):
        self.active_session = "main"
        self.private = set()
        self.sessions = ["main"]

    def is_private(self, name):
        return name in self.private


def make_parser(tmp_path):
    term = FakeTerm()
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    return CommandParser(FakeSessions(), term, config), term


def test_cmd_perm_allow_list_clear(tmp_path, monkeypatch):
    term = FakeTerm()
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    parser = CommandParser(FakeSessions(), term, config)
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        action = request.get("action")
        if action == "list_permissions":
            return {
                "status": "ok",
                "permissions": [
                    {
                        "origin": "https://a.example",
                        "feature": "media-video",
                        "allowed": True,
                    }
                ],
            }
        if action == "clear_permissions":
            return {"status": "ok", "removed": 1}
        return {
            "status": "ok",
            "origin": "https://a.example",
            "feature": "MediaVideoCapture",
            "allowed": request.get("allowed"),
            "private": False,
        }

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)

    parser.parse("/f perm allow a.example/foo camera")
    assert calls[-1]["action"] == "set_permission"
    assert calls[-1]["origin"] == "https://a.example"
    assert calls[-1]["feature"] == "MediaVideoCapture"
    assert calls[-1]["allowed"] is True
    assert "Permission allowed" in term.output()

    term.lines.clear()
    parser.parse("/f perm list")
    out = term.output()
    assert "media-video" in out
    assert "https://a.example" in out

    parser.parse("/f perm bogus")
    assert "Usage: /F PERM" in term.output()
    parser.parse("/f perm allow a.example nope")
    assert "unknown permission feature" in term.output()

    parser.parse("/f perm clear a.example")
    assert calls[-1]["action"] == "clear_permissions"
    assert calls[-1]["origin"] == "https://a.example"


def test_browser_manager_permission_policy(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    path = tmp_path / "permissions.json"
    monkeypatch.setattr(bm, "_permission_store", PermissionStore(path))
    monkeypatch.setattr(bm, "_private_permissions", {})
    monkeypatch.setattr(bm, "windows", {})

    res = bm.handle_ipc_main_thread({
        "action": "set_permission",
        "session": "main",
        "origin": "https://meet.example/path",
        "feature": "camera",
        "allowed": True,
    })
    assert res["status"] == "ok"
    assert res["origin"] == "https://meet.example"
    assert res["feature"] == "media-video"
    assert PermissionStore(path).decision("https://meet.example", "camera") is True
    assert bm._permission_allowed(
        "main", False, "https://meet.example/other", "MediaVideoCapture"
    ) is True
    assert bm._permission_allowed(
        "main", False, "https://other.example", "MediaVideoCapture"
    ) is False

    # Приватное разрешение живёт только в памяти процесса.
    res = bm.handle_ipc_main_thread({
        "action": "set_permission",
        "session": "secret",
        "private": True,
        "origin": "https://meet.example",
        "feature": "mic",
        "allowed": True,
    })
    assert res["status"] == "ok"
    assert bm._permission_allowed(
        "secret", True, "https://meet.example", "MediaAudioCapture"
    ) is True
    assert PermissionStore(path).decision("https://meet.example", "mic") is None
    listed = bm.handle_ipc_main_thread({
        "action": "list_permissions",
        "session": "secret",
        "private": True,
    })
    assert listed["permissions"][0]["feature"] == "media-audio"
    cleared = bm.handle_ipc_main_thread({
        "action": "clear_permissions",
        "session": "secret",
        "private": True,
    })
    assert cleared["removed"] == 1
    assert bm._permission_allowed(
        "secret", True, "https://meet.example", "MediaAudioCapture"
    ) is False
