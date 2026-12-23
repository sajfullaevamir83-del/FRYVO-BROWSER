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

import pytest

from fryvo.core import command_parser as cp_module
from fryvo.core.command_parser import CommandParser
from fryvo.core.config import ConfigStore
from fryvo.core.vault import (
    VaultCorruptedError,
    VaultStore,
    WrongPasswordError,
    generate_password,
)

FAST_KDF = 2**12


def make_vault(tmp_path):
    return VaultStore(tmp_path / "vault" / "vault.json", kdf_n=FAST_KDF)


def test_init_encrypts_entries_and_sets_permissions(tmp_path):
    vault = make_vault(tmp_path)
    vault.init("CorrectHorse1!")
    vault.add("github.com", "alice", "TopSecret123!", url="https://github.com")
    vault.lock()

    path = tmp_path / "vault" / "vault.json"
    raw = path.read_text(encoding="utf-8")
    assert "TopSecret123!" not in raw
    assert "github.com" not in raw
    assert "alice" not in raw
    assert "CorrectHorse1!" not in raw
    doc = json.loads(raw)
    assert doc["version"] == 1
    assert doc["kdf"]["algo"] == "scrypt"
    assert doc["aead"]["algo"] == "AES-256-GCM"
    assert (os.stat(path).st_mode & 0o777) == 0o600
    assert (os.stat(path.parent).st_mode & 0o777) == 0o700


def test_unlock_wrong_password_and_roundtrip(tmp_path):
    vault = make_vault(tmp_path)
    vault.init("master-password-1")
    vault.add("site.example", "bob", "pw1")
    vault.add("other.example", "", "pw2")
    vault.lock()

    other = make_vault(tmp_path)
    with pytest.raises(WrongPasswordError):
        other.unlock("wrong-password")

    other.unlock("master-password-1")
    assert other.unlocked
    entries = {e["site"]: e for e in other.entries()}
    assert entries["site.example"]["login"] == "bob"
    assert entries["site.example"]["password"] == "pw1"
    assert entries["other.example"]["password"] == "pw2"


def test_update_and_delete_entry(tmp_path):
    vault = make_vault(tmp_path)
    vault.init("master-password-1")
    assert vault.add("site.example", "bob", "old") is True
    assert vault.add("SITE.example", "bob2", "new") is False
    entry = vault.get("site.example")
    assert entry["login"] == "bob2"
    assert entry["password"] == "new"
    assert len(vault.entries()) == 1
    removed = vault.delete("site.example")
    assert removed["password"] == "new"
    assert vault.entries() == []


def test_each_save_uses_fresh_nonce(tmp_path):
    vault = make_vault(tmp_path)
    vault.init("master-password-1")
    vault.add("a.example", "u", "p1")
    doc1 = json.loads((tmp_path / "vault" / "vault.json").read_text())
    vault.add("b.example", "u", "p2")
    doc2 = json.loads((tmp_path / "vault" / "vault.json").read_text())
    assert doc1["aead"]["nonce"] != doc2["aead"]["nonce"]


def test_change_master_reencrypts(tmp_path):
    vault = make_vault(tmp_path)
    vault.init("master-password-1")
    vault.add("site.example", "bob", "secret")
    vault.change_master("new-master-password-2")
    vault.lock()

    with pytest.raises(WrongPasswordError):
        make_vault(tmp_path).unlock("master-password-1")
    fresh = make_vault(tmp_path)
    fresh.unlock("new-master-password-2")
    assert fresh.get("site.example")["password"] == "secret"


def test_tampered_ciphertext_is_rejected(tmp_path):
    vault = make_vault(tmp_path)
    vault.init("master-password-1")
    vault.add("site.example", "bob", "secret")
    path = tmp_path / "vault" / "vault.json"
    doc = json.loads(path.read_text())
    cipher = doc["aead"]["ciphertext"]
    doc["aead"]["ciphertext"] = ("A" if cipher[0] != "A" else "B") + cipher[1:]
    path.write_text(json.dumps(doc))

    with pytest.raises((WrongPasswordError, VaultCorruptedError)):
        make_vault(tmp_path).unlock("master-password-1")


def test_corrupted_structure_is_rejected(tmp_path):
    path = tmp_path / "vault" / "vault.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json")
    vault = make_vault(tmp_path)
    with pytest.raises(VaultCorruptedError):
        vault.unlock("master-password-1")

    path.write_text(json.dumps({"version": 1, "kdf": {"algo": "scrypt", "n": 2}}))
    with pytest.raises(VaultCorruptedError):
        vault.unlock("master-password-1")


def test_export_and_import_encrypted(tmp_path):
    vault = make_vault(tmp_path)
    vault.init("master-password-1")
    secret = "UniqueVaultPass987654321"
    vault.add("one.example", "u1", secret)
    backup = tmp_path / "backup.json"
    vault.export_to(str(backup))
    raw = backup.read_text(encoding="utf-8")
    assert "one.example" not in raw and secret not in raw
    assert (os.stat(backup).st_mode & 0o777) == 0o600

    second = VaultStore(tmp_path / "vault2" / "vault.json", kdf_n=FAST_KDF)
    second.init("master-password-2")
    second.add("two.example", "u2", "p2")
    assert second.import_from(str(backup), "master-password-1") == (1, 0)
    assert second.get("one.example")["password"] == secret
    # импорт второго файла с тем же сайтом обновляет запись
    vault.add("two.example", "u2", "p2-new")
    vault.export_to(str(backup))
    added, updated = second.import_from(str(backup), "master-password-1")
    assert added == 0 and updated == 2
    assert second.get("two.example")["password"] == "p2-new"


def test_generate_password_length_and_classes():
    for length in (8, 20, 32):
        password = generate_password(length)
        assert len(password) == length
        assert any(c.islower() for c in password)
        assert any(c.isupper() for c in password)
        assert any(c.isdigit() for c in password)
        assert any(not c.isalnum() for c in password)
    # слишком короткий запрос увеличивается до 8, слишком длинный режется
    assert len(generate_password(3)) == 8
    assert len(generate_password(10000)) == 128


class FakeTerm:
    def __init__(self, secrets=(), confirm_answer=True):
        self.lines = []
        self.secrets = list(secrets)
        self.confirm_answer = confirm_answer
        self.confirm_questions = []

    def print(self, text):
        self.lines.append(text)

    def print_raw(self, text):
        self.lines.append(text)

    def confirm(self, question):
        self.confirm_questions.append(question)
        return bool(self.confirm_answer)

    def read_secret(self, prompt="Password: "):
        assert self.secrets, f"unexpected secret prompt: {prompt}"
        return self.secrets.pop(0)

    def output(self):
        return "\n".join(self.lines)


class FakeSessions:
    active_session = "main"
    private = set()
    sessions = ["main"]

    def is_private(self, name):
        return False


def test_vault_commands_do_not_print_password_in_list(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    term = FakeTerm(["MasterPass123!", "MasterPass123!", "TopSecret123!", "TopSecret123!"])
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    parser = CommandParser(FakeSessions(), term, config)
    parser.vault = VaultStore(
        tmp_path / "data" / "vault" / "vault.json", kdf_n=FAST_KDF
    )

    parser.parse("/f vault init")
    parser.parse("/f vault add github.com alice")
    parser.parse("/f vault list")
    out = term.output()
    assert "github.com — alice" in out
    assert "TopSecret123!" not in out
    # мастер-пароль и пароль сайта не попали в аргументы команд
    assert all(s not in line for line in term.lines for s in ("MasterPass123!", "TopSecret123!"))

    parser.parse("/f vault lock")
    assert not parser.vault.unlocked
    term.secrets = ["MasterPass123!"]
    parser.parse("/f vault get github.com")
    assert "TopSecret123!" in term.output()

    # Удаление записи требует подтверждения; отмена ничего не стирает.
    term.confirm_answer = False
    term.lines.clear()
    parser.parse("/f vault del github.com")
    assert "Cancelled." in term.output()
    parser.parse("/f vault list")
    assert "github.com — alice" in term.output()
    assert "Warning:" in term.confirm_questions[-1]

    term.confirm_answer = True
    parser.parse("/f vault del github.com")
    parser.parse("/f vault list")
    assert "Vault is empty." in term.output()


def test_vault_matching_entries_by_host():
    from fryvo.core.vault import matching_entries

    entries = [
        {"site": "github.com", "login": "a", "password": "p"},
        {"site": "login.github.com", "login": "b", "password": "p"},
        {"site": "example", "login": "c", "password": "p",
         "url": "https://app.example.org/login"},
        {"site": "other.example", "login": "d", "password": "p"},
    ]
    matches = matching_entries(entries, "https://github.com/session")
    assert [e["site"] for e in matches] == ["github.com", "login.github.com"]
    matches = matching_entries(entries, "app.example.org")
    assert matches[0]["site"] == "example"
    assert matching_entries(entries, "example")[0]["site"] == "example"
    assert matching_entries(entries, "https://unrelated.test") == []
    assert matching_entries(entries, "") == []


def test_vault_fill_sends_credentials_for_current_page(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    term = FakeTerm(["MasterPass123!", "MasterPass123!", "TopSecret123!", "TopSecret123!"])
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    parser = CommandParser(FakeSessions(), term, config)
    parser.vault = VaultStore(
        tmp_path / "data" / "vault" / "vault.json", kdf_n=FAST_KDF
    )
    calls = []

    def fake_send(request, timeout=2.0):
        calls.append(request)
        if request["action"] == "get_sessions_info":
            return {
                "status": "ok",
                "sessions": [{
                    "name": "main",
                    "url": "https://github.com/login",
                }],
            }
        if request["action"] == "autofill":
            return {"status": "ok", "user": True, "pass": True}
        return {"status": "ok"}

    monkeypatch.setattr(cp_module, "send_ipc", fake_send)
    parser.parse("/f vault init")
    parser.parse("/f vault add github.com alice")
    term.lines.clear()
    parser.parse("/f vault fill")
    assert calls[-1]["action"] == "autofill"
    assert calls[-1]["login"] == "alice"
    assert calls[-1]["password"] == "TopSecret123!"
    out = term.output()
    assert "Filled login and password for github.com" in out
    assert "TopSecret123!" not in out

    # Явный сайт и отсутствие совпадения.
    calls.clear()
    parser.parse("/f vault fill missing.example")
    assert "No vault entry matches" in term.output()


def test_autofill_script_encodes_values_and_reports_fields(monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    script = bm._autofill_script('al"ice', "p'w</script>")
    assert 'al\\"ice' in script
    assert "p'w</script>" in script
    assert "submit" not in script.lower().split("//")[0]

    class FakePage:
        def runJavaScript(self, code, callback):
            assert "querySelectorAll" in code
            callback({"ok": True, "user": True, "pass": True})

    assert bm._autofill_page(FakePage(), "alice", "secret") == {
        "user": True,
        "pass": True,
    }
    assert bm._autofill_page(None, "alice", "secret") is None


def test_ipc_autofill_validation(monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from fryvo import browser_manager as bm

    class FakeWin:
        def __init__(self):
            self.calls = []

        def fill_credentials(self, login, password):
            self.calls.append((login, password))
            return {"user": True, "pass": True}

    win = FakeWin()
    monkeypatch.setattr(bm, "windows", {"main": win})
    res = bm.handle_ipc_main_thread({
        "action": "autofill",
        "session": "main",
        "login": "alice",
        "password": "secret",
    })
    assert res == {"status": "ok", "user": True, "pass": True}
    assert win.calls == [("alice", "secret")]
    assert bm.handle_ipc_main_thread({
        "action": "autofill",
        "session": "missing",
        "login": "alice",
        "password": "secret",
    })["status"] == "error"
    assert bm.handle_ipc_main_thread({
        "action": "autofill",
        "session": "main",
        "login": 5,
        "password": "secret",
    })["status"] == "error"


def test_vault_command_wrong_master_and_gen(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    term = FakeTerm(["MasterPass123!", "MasterPass123!"])
    config = ConfigStore(str(tmp_path / "config" / "config.json"))
    parser = CommandParser(FakeSessions(), term, config)
    parser.vault = VaultStore(
        tmp_path / "data" / "vault" / "vault.json", kdf_n=FAST_KDF
    )
    parser.parse("/f vault init")
    parser.parse("/f vault lock")
    term.secrets = ["wrong-password"]
    parser.parse("/f vault get anything")
    assert "wrong master password" in term.output()

    term.secrets = []
    term.lines.clear()
    parser.parse("/f vault gen 24")
    assert "Generated password" in term.output()
    assert len(term.output().split(": ")[-1]) == 24
