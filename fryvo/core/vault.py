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

"""Зашифрованное локальное хранилище паролей (vault).

Формат файла ~/.local/share/fryvo/vault/vault.json:
  version, kdf (scrypt: n, r, p, salt), aead (AES-256-GCM: nonce, ciphertext)
Шифруется весь payload целиком (сайты, логины, пароли, заметки), поэтому
из файла не утекают даже имена сайтов. Мастер-пароль нигде не хранится:
из него через scrypt выводится ключ, а тег AES-GCM проверяет его
правильность (неверный пароль -> InvalidTag).

Ключ живёт только в памяти процесса CLI; демон и IPC о vault не знают.
"""
import base64
import contextlib
import hashlib
import json
import os
import secrets
import shutil
import string
import subprocess
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from fryvo.core.lock import FileLock
from fryvo.core.paths import data_home, ensure_private_dir, harden_fd

VAULT_VERSION = 1
KDF_ALGO = "scrypt"
KDF_N = 2**15
KDF_R = 8
KDF_P = 1
KDF_MAXMEM = 128 * 1024 * 1024
SALT_LEN = 16
NONCE_LEN = 12
KEY_LEN = 32
MIN_MASTER_LEN = 8
DEFAULT_IDLE_TIMEOUT = 300
DEFAULT_PASSWORD_LEN = 20
MAX_PASSWORD_LEN = 128
MAX_SITE_LEN = 200
MAX_LOGIN_LEN = 300
MAX_PASSWORD_LEN_STORED = 1024
_AAD = b"fryvo-vault:v1"


def _host(value):
    """Достать hostname из URL или домена; None, если это не адрес."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw or " " in raw:
        return None
    if "://" not in raw:
        raw = "https://" + raw
    try:
        from urllib.parse import urlsplit

        parts = urlsplit(raw)
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    if not host or "." not in host:
        return None
    return host[4:] if host.startswith("www.") else host


def _entry_host(entry):
    value = entry.get("url") or entry.get("site") or ""
    return _host(value)


def matching_entries(entries, target):
    """Записи vault, подходящие под URL/домен/имя сайта, лучшие первыми."""
    if not isinstance(target, str) or not target.strip():
        return []
    raw = target.strip()
    wanted = _host(raw)
    exact = []
    scored = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        site = str(entry.get("site", "")).strip().lower()
        if raw.lower() == site:
            exact.append(entry)
            continue
        host = _entry_host(entry)
        if wanted is None or host is None:
            continue
        if wanted == host:
            scored.append((3, len(host), entry))
        elif wanted.endswith("." + host):
            scored.append((2, len(host), entry))
        elif host.endswith("." + wanted):
            scored.append((1, len(host), entry))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    result = []
    for entry in exact + [item[2] for item in scored]:
        if entry not in result:
            result.append(entry)
    return result


class VaultError(RuntimeError):
    """Базовая ошибка хранилища."""


class VaultExistsError(VaultError):
    pass


class VaultNotFoundError(VaultError):
    pass


class WrongPasswordError(VaultError):
    pass


class VaultCorruptedError(VaultError):
    pass


def vault_path():
    return data_home() / "vault" / "vault.json"


def _b64e(value):
    return base64.b64encode(value).decode("ascii")


def _b64d(value, field):
    if not isinstance(value, str):
        raise VaultCorruptedError(f"invalid {field}")
    try:
        return base64.b64decode(value.encode("ascii"), validate=True)
    except Exception as exc:
        raise VaultCorruptedError(f"invalid {field}") from exc


def _validate_master(master):
    if not isinstance(master, str) or len(master) < MIN_MASTER_LEN:
        raise VaultError(
            f"Master password must be at least {MIN_MASTER_LEN} characters."
        )
    if len(master) > 1024:
        raise VaultError("Master password is too long.")


def derive_key(master, salt, n=KDF_N, r=KDF_R, p=KDF_P):
    return hashlib.scrypt(
        master.encode("utf-8"),
        salt=salt,
        n=int(n),
        r=int(r),
        p=int(p),
        maxmem=KDF_MAXMEM,
        dklen=KEY_LEN,
    )


def generate_password(length=DEFAULT_PASSWORD_LEN):
    """Криптостойкий пароль с обязательными буквами/цифрами/символами."""
    try:
        length = int(length)
    except (TypeError, ValueError):
        length = DEFAULT_PASSWORD_LEN
    length = max(8, min(MAX_PASSWORD_LEN, length))
    classes = (
        string.ascii_lowercase,
        string.ascii_uppercase,
        string.digits,
        "!@#$%^&*()-_=+[]{};:,.?",
    )
    chars = [secrets.choice(group) for group in classes]
    pool = "".join(classes)
    chars.extend(secrets.choice(pool) for _ in range(length - len(chars)))
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def copy_to_clipboard(text):
    """Скопировать секрет в системный буфер (без передачи через argv)."""
    candidates = (
        ["wl-copy"],
        ["xclip", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--input"],
    )
    for command in candidates:
        if shutil.which(command[0]) is None:
            continue
        try:
            subprocess.run(
                command,
                input=text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=True,
            )
            return True
        except Exception:
            continue
    return False


class VaultStore:
    def __init__(self, path=None, kdf_n=KDF_N, kdf_r=KDF_R, kdf_p=KDF_P):
        self.path = Path(path) if path else vault_path()
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self._kdf_defaults = (kdf_n, kdf_r, kdf_p)
        self._key = None
        self._entries = None
        self._salt = None
        self._kdf = None
        self._last_used = 0.0

    # ---------- состояние ----------
    @property
    def unlocked(self):
        return self._key is not None and self._entries is not None

    def exists(self):
        return self.path.exists()

    def touch(self):
        self._last_used = time.monotonic()

    def is_idle(self, timeout):
        if not self.unlocked:
            return False
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            return False
        if timeout <= 0:
            return False
        return (time.monotonic() - self._last_used) >= timeout

    def lock(self):
        # В Python нельзя надёжно затереть строки/bytes в куче, но ссылки
        # на ключ и расшифрованные записи сразу теряются.
        self._key = None
        self._entries = None
        self._salt = None
        self._kdf = None
        self._last_used = 0.0

    @contextlib.contextmanager
    def _locked(self):
        ensure_private_dir(self.path.parent)
        lock = FileLock(self.lock_path)
        try:
            lock.acquire()
        except OSError:
            yield
            return
        try:
            yield
        finally:
            lock.release()

    # ---------- шифрование/запись ----------
    def _new_params(self, salt):
        n, r, p = self._kdf_defaults
        return {"algo": KDF_ALGO, "n": int(n), "r": int(r), "p": int(p),
                "salt": _b64e(salt)}

    def _write_encrypted(self, key, entries, kdf):
        payload = {
            "entries": entries,
            "updated": int(time.time()),
        }
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        nonce = secrets.token_bytes(NONCE_LEN)
        ciphertext = AESGCM(key).encrypt(nonce, raw, _AAD)
        document = {
            "version": VAULT_VERSION,
            "kdf": kdf,
            "aead": {
                "algo": "AES-256-GCM",
                "nonce": _b64e(nonce),
                "ciphertext": _b64e(ciphertext),
            },
        }
        tmp = self.path.with_name(self.path.name + ".tmp")
        with self._locked():
            try:
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                harden_fd(fd, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(document, f, ensure_ascii=False, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.path)
            except OSError:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise

    def _read_document(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                document = json.load(f)
        except FileNotFoundError as exc:
            raise VaultNotFoundError("vault does not exist") from exc
        except (OSError, ValueError) as exc:
            raise VaultCorruptedError("vault file is unreadable") from exc
        if not isinstance(document, dict):
            raise VaultCorruptedError("vault file has invalid format")
        if document.get("version") != VAULT_VERSION:
            raise VaultCorruptedError("unsupported vault version")
        kdf = document.get("kdf")
        aead = document.get("aead")
        if not isinstance(kdf, dict) or not isinstance(aead, dict):
            raise VaultCorruptedError("vault file has invalid format")
        if kdf.get("algo") != KDF_ALGO:
            raise VaultCorruptedError("unsupported kdf")
        if aead.get("algo") != "AES-256-GCM":
            raise VaultCorruptedError("unsupported cipher")
        try:
            n, r, p = int(kdf["n"]), int(kdf["r"]), int(kdf["p"])
        except (KeyError, TypeError, ValueError) as exc:
            raise VaultCorruptedError("invalid kdf parameters") from exc
        if not (2**10 <= n <= 2**16 and 1 <= r <= 16 and 1 <= p <= 16):
            raise VaultCorruptedError("invalid kdf parameters")
        salt = _b64d(kdf.get("salt"), "salt")
        if len(salt) < 8:
            raise VaultCorruptedError("invalid salt")
        nonce = _b64d(aead.get("nonce"), "nonce")
        ciphertext = _b64d(aead.get("ciphertext"), "ciphertext")
        if len(nonce) != NONCE_LEN or not ciphertext:
            raise VaultCorruptedError("invalid ciphertext")
        return kdf, n, r, p, salt, nonce, ciphertext

    @staticmethod
    def _clean_entries(raw):
        if not isinstance(raw, list):
            raise VaultCorruptedError("invalid entries")
        result = []
        seen = set()
        for item in raw:
            if not isinstance(item, dict):
                continue
            site = item.get("site")
            if not isinstance(site, str) or not site.strip():
                continue
            key = site.strip().lower()
            if key in seen:
                continue
            seen.add(key)
            entry = {
                "site": site.strip(),
                "login": item.get("login") if isinstance(item.get("login"), str) else "",
                "password": item.get("password") if isinstance(item.get("password"), str) else "",
                "url": item.get("url") if isinstance(item.get("url"), str) else "",
                "note": item.get("note") if isinstance(item.get("note"), str) else "",
            }
            result.append(entry)
        return result

    def _open_document(self, master):
        if not isinstance(master, str) or not master:
            raise WrongPasswordError("empty master password")
        kdf, n, r, p, salt, nonce, ciphertext = self._read_document()
        key = derive_key(master, salt, n, r, p)
        try:
            plaintext = AESGCM(key).decrypt(nonce, ciphertext, _AAD)
        except InvalidTag as exc:
            raise WrongPasswordError("wrong master password") from exc
        except Exception as exc:
            raise VaultCorruptedError("vault decryption failed") from exc
        try:
            payload = json.loads(plaintext.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise VaultCorruptedError("vault payload is corrupted") from exc
        if not isinstance(payload, dict):
            raise VaultCorruptedError("vault payload has invalid format")
        entries = self._clean_entries(payload.get("entries", []))
        return key, kdf, salt, entries

    # ---------- операции ----------
    def init(self, master):
        _validate_master(master)
        if self.exists():
            raise VaultExistsError("vault already exists")
        salt = secrets.token_bytes(SALT_LEN)
        n, r, p = self._kdf_defaults
        key = derive_key(master, salt, n, r, p)
        kdf = self._new_params(salt)
        self._write_encrypted(key, [], kdf)
        self._key = key
        self._salt = salt
        self._kdf = kdf
        self._entries = []
        self.touch()

    def unlock(self, master):
        key, kdf, salt, entries = self._open_document(master)
        self._key = key
        self._kdf = kdf
        self._salt = salt
        self._entries = entries
        self.touch()

    def _require_unlocked(self):
        if not self.unlocked:
            raise VaultError("vault is locked")
        self.touch()

    def _save(self):
        self._require_unlocked()
        self._write_encrypted(self._key, self._entries, self._kdf)

    def entries(self):
        self._require_unlocked()
        return [dict(entry) for entry in self._entries]

    def get(self, site):
        self._require_unlocked()
        key = (site or "").strip().lower()
        if not key:
            return None
        for entry in self._entries:
            if entry["site"].lower() == key:
                return dict(entry)
        return None

    def find_for_url(self, target):
        """Подходящие записи для URL/домена (без раскрытия всех записей)."""
        self._require_unlocked()
        return matching_entries(self._entries, target)

    def add(self, site, login, password, url="", note=""):
        self._require_unlocked()
        site = (site or "").strip()
        if not site:
            raise VaultError("site name is empty")
        if len(site) > MAX_SITE_LEN:
            raise VaultError("site name is too long")
        login = (login or "").strip()
        if len(login) > MAX_LOGIN_LEN:
            raise VaultError("login is too long")
        if len(password or "") > MAX_PASSWORD_LEN_STORED:
            raise VaultError("password is too long")
        entry = {
            "site": site,
            "login": login,
            "password": password or "",
            "url": (url or "").strip(),
            "note": (note or "").strip(),
        }
        key = site.lower()
        for index, existing in enumerate(self._entries):
            if existing["site"].lower() == key:
                self._entries[index] = entry
                self._save()
                self.touch()
                return False
        self._entries.append(entry)
        self._save()
        self.touch()
        return True

    def delete(self, site):
        self._require_unlocked()
        key = (site or "").strip().lower()
        for index, existing in enumerate(self._entries):
            if existing["site"].lower() == key:
                removed = self._entries.pop(index)
                self._save()
                self.touch()
                return removed
        return None

    def change_master(self, new_master):
        self._require_unlocked()
        _validate_master(new_master)
        salt = secrets.token_bytes(SALT_LEN)
        n, r, p = self._kdf_defaults
        key = derive_key(new_master, salt, n, r, p)
        kdf = self._new_params(salt)
        self._write_encrypted(key, self._entries, kdf)
        self._key = key
        self._salt = salt
        self._kdf = kdf
        self.touch()

    def export_to(self, path):
        """Сохранить зашифрованную копию vault (без расшифровки)."""
        if not self.exists():
            raise VaultNotFoundError("vault does not exist")
        raw_path = (path or "").strip()
        if not raw_path:
            raise VaultError("empty export path")
        target = Path(os.path.expanduser(raw_path))
        try:
            if target.resolve() == self.path.resolve():
                raise VaultError("source and destination are the same file")
        except OSError:
            pass
        data = self.path.read_bytes()
        ensure_private_dir(target.parent)
        tmp = target.with_name(target.name + ".tmp")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            harden_fd(fd, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, target)
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return target

    def import_from(self, path, master):
        """Слить записи из другого зашифрованного vault в текущий."""
        self._require_unlocked()
        source = Path(os.path.expanduser((path or "").strip()))
        if not source.is_file():
            raise VaultNotFoundError("file not found")
        other = VaultStore(source)
        other.unlock(master)
        try:
            imported = other.entries()
        finally:
            other.lock()
        known = {entry["site"].lower() for entry in self._entries}
        added = updated = 0
        for entry in imported:
            key = entry["site"].lower()
            if key in known:
                for index, existing in enumerate(self._entries):
                    if existing["site"].lower() == key:
                        self._entries[index] = entry
                        updated += 1
                        break
            else:
                self._entries.append(entry)
                known.add(key)
                added += 1
        if added or updated:
            self._save()
            self.touch()
        return added, updated
