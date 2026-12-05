"""A lock on a file that holds between processes and that the OS lets go when its process ends,
however it ends: `flock` on Mac and Linux, `LockFileEx` on Windows. A lock is shared (any number of
holders at once) or exclusive (one holder and nobody sharing)."""

import os
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from types import TracebackType
from typing import Literal, Self

from atlas import no_follow

Mode = Literal["shared", "exclusive"]


class LockFile:
    """A lock file, opened without following a link and made private to the user if new, and the
    lock this holder has on it: none until `take`, let go at `close`. Two holders of one path
    contend even within one process, so a process must not take a lock it holds again."""

    def __init__(self, path: Path) -> None:
        self._descriptor = no_follow.open_file(path, os.O_RDWR | os.O_CREAT, 0o600)
        self._held = False
        if sys.platform != "win32":
            os.fchmod(self._descriptor, 0o600)  # a file made before may be readable by others

    def take(self, mode: Mode = "exclusive", *, wait: bool = True) -> bool:
        """Whether this holder now has the lock in `mode`. With `wait` it waits for other holders
        to let go, so always True; without, False when another holds it in a mode `mode` can't
        share."""
        if self._held:
            raise RuntimeError("This lock is already held.")
        self._held = _lock(self._descriptor, mode, wait=wait)
        return self._held

    def close(self) -> None:
        """Let go of the lock, if held, and close the file."""
        try:
            if self._held:
                _unlock(self._descriptor)
                self._held = False
        finally:
            os.close(self._descriptor)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()


@contextmanager
def held(path: Path) -> Generator[None]:
    """`path` locked exclusively for the block, after any other holder lets go."""
    with LockFile(path) as lock:
        lock.take()
        yield


if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _Overlapped(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _LockFileEx = _kernel32.LockFileEx
    _LockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    ]
    _LockFileEx.restype = wintypes.BOOL
    _UnlockFileEx = _kernel32.UnlockFileEx
    _UnlockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_Overlapped),
    ]
    _UnlockFileEx.restype = wintypes.BOOL
    _EXCLUSIVE, _FAIL_IMMEDIATELY, _LOCK_VIOLATION = 0x2, 0x1, 33

    def _lock(descriptor: int, mode: Mode, *, wait: bool) -> bool:
        # The first byte stands for the whole file; Windows locks a range even past the end.
        flags = (_EXCLUSIVE if mode == "exclusive" else 0) | (0 if wait else _FAIL_IMMEDIATELY)
        handle = msvcrt.get_osfhandle(descriptor)
        if _LockFileEx(handle, flags, 0, 1, 0, ctypes.byref(_Overlapped())):
            return True
        error = ctypes.get_last_error()
        if error == _LOCK_VIOLATION and not wait:
            return False
        raise ctypes.WinError(error)

    def _unlock(descriptor: int) -> None:
        handle = msvcrt.get_osfhandle(descriptor)
        if not _UnlockFileEx(handle, 0, 1, 0, ctypes.byref(_Overlapped())):
            raise ctypes.WinError(ctypes.get_last_error())

else:
    import fcntl

    _FLOCK = {"shared": fcntl.LOCK_SH, "exclusive": fcntl.LOCK_EX}

    def _lock(descriptor: int, mode: Mode, *, wait: bool) -> bool:
        try:
            fcntl.flock(descriptor, _FLOCK[mode] | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError:
            return False
        return True

    def _unlock(descriptor: int) -> None:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
