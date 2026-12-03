"""Deleting a folder and everything in it, read-only files included, saying so when anything is
left: Windows won't delete a read-only file (git keeps its objects read-only) or a file a program
holds open, and a delete that skips them quietly would keep what the user asked to forget."""

import os
import shutil
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any


def delete_folder(folder: Path) -> None:
    """Delete `folder` and everything in it; a folder already gone is no error. When anything in
    it can't be deleted, deletes all else it can and raises the first file's OSError."""
    left: list[OSError] = []

    def failed(delete: Callable[[str], Any], path: str, error: BaseException) -> None:
        if isinstance(error, FileNotFoundError):
            return
        if not isinstance(error, OSError):
            raise error
        # Elsewhere a file's own mode never stops its delete.
        if isinstance(error, PermissionError) and sys.platform == "win32":
            try:
                os.chmod(path, stat.S_IWRITE)
                delete(path)
                return
            except OSError as again:
                error = again
        left.append(error)

    shutil.rmtree(folder, onexc=failed)
    if left:
        raise left[0]
