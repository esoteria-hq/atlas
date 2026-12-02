"""The memory files on disk: where each is, its lock, a strict read, an atomic write and a
JSON-lines file's records."""

import fcntl
import os
import tempfile
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path

from atlas import paths
from atlas.memory.layout import Target


def path_of(target: Target) -> Path:
    return paths.user_file() if target == "user" else paths.memory_file()


def snapshot_lock() -> Path:
    """The path whose lock every writer takes first, across both files and the daily files."""
    return paths.memory_file().with_name("snapshot")


def read_raw(path: Path) -> str | None:
    """The file's text ("" when missing), or None when it exists but can't be read.

    Decoding stays strict: a lossy read that a write then saves would destroy the real bytes.
    `utf-8-sig` drops a BOM an editor left at the start.
    """
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


@contextmanager
def file_lock(path: Path) -> Generator[None]:
    """An exclusive lock on `<file>.lock`, a separate file, so the memory file itself can be
    replaced atomically. Every writer of the memory files, in any process, takes it; a process
    must not take the same one twice."""
    lock = path.with_name(path.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(descriptor, 0o600)  # the umask may have loosened the creation mode
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def write_file(path: Path, text: str) -> None:
    """Write a temporary file beside `path`, then rename it over: readers never see half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".mem_")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except OSError as error:
        with suppress(OSError):
            os.unlink(temporary)
        raise RuntimeError(f"Failed to write memory file {path}: {error}") from error


def append_records(path: Path, lines: str, *, synced: bool = False) -> None:
    """Add `lines` (each a record ending in "\n") to a JSON-lines memory file, on a line of their
    own: a crash mid-append leaves a record with no line end, which the next would otherwise run
    into and be lost with. `synced` waits for the disk. Raises OSError."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as file:
        if file.tell():
            file.seek(-1, os.SEEK_END)
            if file.read(1) != b"\n":
                lines = "\n" + lines
        file.write(lines.encode("utf-8"))
        if synced:
            file.flush()
            os.fsync(file.fileno())


def records(raw: str) -> list[str]:
    """The records of a JSON-lines memory file, split at "\\n" alone, empty pieces skipped:
    `json.dumps(..., ensure_ascii=False)` leaves U+2028, U+2029 and U+0085 raw inside a record,
    and `splitlines` would break the record at them (Grok Bot's memory parser splits on "\\n")."""
    return [line for line in raw.split("\n") if line]
