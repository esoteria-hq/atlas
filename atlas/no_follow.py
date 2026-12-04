"""Opening a file without following a link to somewhere else. Mac and Linux refuse the link as they
open (`O_NOFOLLOW`, each folder on the way opened from the one before it). Windows has neither, so
there the path must not be a reparse point (a symbolic link or a junction) before the open, and
must still be the file that was opened after it."""

import errno
import os
import stat
import sys
from contextlib import suppress
from pathlib import Path


def open_file(path: Path, flags: int, mode: int = 0o777) -> int:
    """`os.open(path, flags, mode)` that raises OSError (ELOOP) when `path` is a link, the file's
    bytes read untranslated. On Mac and Linux it never waits on a FIFO found at `path`."""
    if sys.platform != "win32":
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, mode)
    # A missing file is os.open's to report, or to create.
    with suppress(FileNotFoundError):
        _not_a_link(path)
    descriptor = os.open(path, flags | os.O_BINARY, mode)
    try:
        if not os.path.samestat(os.fstat(descriptor), _not_a_link(path)):
            raise OSError(errno.ELOOP, "The file changed while it was opened.", str(path))
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def open_within(root: Path, name: str) -> int:
    """`root / name` opened to read, with no link followed at `root`, at any folder between or at
    the file."""
    parts = Path(name).parts
    if sys.platform == "win32":
        for depth in range(len(parts)):
            _not_a_link(root.joinpath(*parts[:depth]))
        return open_file(root.joinpath(*parts), os.O_RDONLY)
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
        return os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
    finally:
        os.close(descriptor)


if sys.platform == "win32":

    def _not_a_link(path: Path) -> os.stat_result:
        """`path`'s own status. Raises OSError (ELOOP) when it is a reparse point."""
        status = os.lstat(path)
        if status.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError(errno.ELOOP, "Atlas doesn't follow a link here.", str(path))
        return status
