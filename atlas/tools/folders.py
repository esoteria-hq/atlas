"""How a file tool's path is read the one way everywhere (the file tools, step words, `acts` and
publishing), and whether it names the Notepad, before anything is asked."""

from atlas.home_paths import as_shown
from atlas.store import notepad

# The session's Notepad (docs/adr/2026-10-14-the-notepad-lives-on-the-server.md).
NOTEPAD = notepad.FOLDER


def plain(path: str) -> str:
    """`path` without a leading `./` or `/`, without the cloud computer's `data/` root, and with
    the home folder's machine path (`/data/home`) as `~`."""
    return as_shown(path).removeprefix("./").removeprefix("/").removeprefix("data/")


def in_notepad(path: object) -> bool:
    """Whether `path` is the Notepad or a page in it."""
    if not isinstance(path, str):
        return False
    shown = plain(path)
    return shown == NOTEPAD.rstrip("/") or shown.startswith(NOTEPAD)
