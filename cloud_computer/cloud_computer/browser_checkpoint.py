"""A disk checkpoint retains a safe address without closing Chrome or promising RAM recovery.

The note is swapped into place whole, so a machine stopping mid-write leaves the old note or the
new one; a note that still can't be read starts the task's browser on a blank page.
"""

import json
import os
from contextlib import suppress
from pathlib import Path
from typing import cast


def page_note(data_dir: Path) -> Path:
    """Where the browser on `data_dir` notes the page its next start reopens."""
    return data_dir / "browser-profile" / "atlas-page.json"


def checkpoint(path: Path, url: str | None) -> None:
    if not url:
        return
    # A fixed name: a copy left by a crash is simply overwritten by the next checkpoint.
    staged = path.with_name(f".{path.name}.tmp")
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(descriptor, "w") as stream:
            json.dump({"url": url}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staged, path)
    except BaseException:
        with suppress(OSError):
            staged.unlink()
        raise
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


def saved_url(path: Path) -> str:
    """Only a saved web address may be reopened after a cold browser start; anything else is ""."""
    try:
        stored: object = json.loads(path.read_bytes()) if path.is_file() else None
    except (OSError, ValueError):
        return ""
    url = cast(dict[str, object], stored).get("url", "") if isinstance(stored, dict) else ""
    return url if isinstance(url, str) and url.startswith(("http://", "https://")) else ""
