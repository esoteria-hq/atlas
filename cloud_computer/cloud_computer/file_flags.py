"""How the service opens its own records and syncs their folders, on every platform it runs on.

Windows has no `O_NOFOLLOW` or `O_NONBLOCK` and can't open a folder to sync it.
"""

import os
from pathlib import Path

NOFOLLOW: int = getattr(os, "O_NOFOLLOW", 0)
NONBLOCK: int = getattr(os, "O_NONBLOCK", 0)


def sync_folder(folder: Path, *, follow_link: bool = True) -> None:
    """Flush `folder`'s entries to disk, so a file just renamed into it stays; nothing on
    Windows. With `follow_link` False a link in `folder`'s place is refused (OSError)."""
    # NTFS journals a rename itself, so Windows needs no folder sync.
    if os.name == "nt":
        return
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | (0 if follow_link else NOFOLLOW))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
