"""The cloud computer's home folder as the model names it: its own folders, `~/…` for its machine
path, and which `~/` paths are in it rather than on the user's Mac; and an old task's own folder
from before it, named by the task's digest
(docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md)."""

import hashlib
import re
from collections.abc import Collection

# The home folder's machine path, as a whole path segment (`/data/homework` is something else).
_ON_THE_MACHINE = re.compile(r"(?<![\w./-])/data/home(?=/|(?![\w.-]))")
# The home folder's own folders, coding jobs' among them (a job on the Mac works in
# `~/Atlas/coding-jobs/`). No Mac path Atlas's Mac tools give begins with one (the Mac's own is
# `~/Downloads`), so a `~/` path into one is on the cloud computer.
CHATS, ROUTINES, UPLOADS, DOWNLOADS, EARLIER, CODING_JOBS = (
    "chats",
    "routines",
    "uploads",
    "downloads",
    "earlier",
    "coding-jobs",
)
OWN_FOLDERS = frozenset({CHATS, ROUTINES, UPLOADS, DOWNLOADS, EARLIER, CODING_JOBS})
# The task folder of a run that is neither a chat's nor a routine's: the home folder's top.
TOP = "~"
# An old task's own folder written in full (`/data/tasks/<digest>/…`, old transcripts), its
# digest (`task_digest`) captured.
OLD_TASK_FOLDER = re.compile(r"^/data/tasks/([0-9a-f]{64})/")


def task_digest(task_id: str) -> str:
    """The digest naming a task's own folder on the cloud computer."""
    return hashlib.sha256(task_id.encode()).hexdigest()


def as_shown(text: str) -> str:
    """`text` with each of the home folder's machine paths (`/data/home/…`) as `~/…`."""
    return _ON_THE_MACHINE.sub("~", text)


def shown(folder: str) -> str:
    """A task folder (relative to the home folder, or `TOP`) as the model names it: `~/<folder>`."""
    return TOP if folder == TOP else f"{TOP}/{folder}"


def in_home_folder(path: str, moved_folders: Collection[str] = ()) -> bool:
    """Whether a `~/` path is in one of the home folder's own folders or in one of
    `moved_folders`, the folders old Projects moved to at its top as the cloud computer named
    them (`home_moves.moved_folders`), matched exactly."""
    if not path.startswith("~/"):
        return False
    first = path[2:].split("/", 1)[0]
    return first in OWN_FOLDERS or first in moved_folders
