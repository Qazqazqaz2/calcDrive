from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO


@dataclass
class SingleInstanceLock:
    """
    Cross-platform single-instance lock using an OS-level file lock.

    Keep the returned instance alive for as long as the process should be unique.
    """

    path: Path
    _fh: BinaryIO

    @staticmethod
    def acquire(path: str | Path) -> "SingleInstanceLock":
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        fh = open(p, "a+b")

        try:
            if _is_windows():
                import msvcrt

                # Lock first byte; if already locked => another instance.
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            raise

        # Write PID for debugging/ops (best effort).
        try:
            fh.seek(0)
            fh.truncate(0)
            fh.write(f"{_pid()}\n".encode("utf-8"))
            fh.flush()
        except Exception:
            pass

        return SingleInstanceLock(path=p, _fh=fh)

    def release(self) -> None:
        try:
            if _is_windows():
                import msvcrt

                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        finally:
            try:
                self._fh.close()
            except Exception:
                pass


def _pid() -> int:
    import os

    return os.getpid()


def _is_windows() -> bool:
    import os

    return os.name == "nt"

