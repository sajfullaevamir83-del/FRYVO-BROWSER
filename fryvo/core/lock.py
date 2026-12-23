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

"""Межпроцессная блокировка файлов через flock."""
import os
from pathlib import Path

from fryvo.core.paths import ensure_private_dir, harden_fd

try:
    import fcntl
except ImportError:  # не POSIX - работаем без блокировки
    fcntl = None


class LockError(RuntimeError):
    pass


class LockHeldError(LockError):
    pass


class FileLock:
    """Эксклюзивная блокировка файла.

    Файл блокировки не удаляется: flock привязан к открытому файлу, а
    удаление позволило бы двум процессам заблокировать разные inode.
    """

    def __init__(self, path):
        self.path = Path(path)
        self._fd = None

    @property
    def locked(self):
        return self._fd is not None

    def acquire(self, blocking=True):
        if self._fd is not None:
            return
        ensure_private_dir(self.path.parent)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        harden_fd(fd, 0o600)
        try:
            if fcntl is not None:
                flags = fcntl.LOCK_EX
                if not blocking:
                    flags |= fcntl.LOCK_NB
                try:
                    fcntl.flock(fd, flags)
                except OSError as e:
                    if not blocking:
                        raise LockHeldError(
                            f"Lock is already held: {self.path}"
                        ) from e
                    raise
            try:
                os.ftruncate(fd, 0)
                os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            except OSError:
                pass
            self._fd = fd
        except BaseException:
            os.close(fd)
            raise

    def release(self):
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            if fcntl is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
        finally:
            os.close(fd)

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False
