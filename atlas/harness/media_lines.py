"""The files a chat answer names on MEDIA: lines (Hermes's delivery), outside code fences, each path
in the one spelling a published file records (`~/…`, or `work/…` for a task with no folder in the
home folder)."""

import re
from collections.abc import Collection

from atlas.home_paths import OLD_TASK_FOLDER, TOP, in_home_folder
from atlas.store.published_files import normal_path

_PREFIX = "MEDIA:"
# A fence's run of three or more backticks or tildes, at most three spaces in (CommonMark).
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")

type Fence = tuple[str, int]


def media_paths(
    text: str,
    *,
    task_digest: str | None = None,
    folder: str | None = None,
    moved_folders: Collection[str] = (),
) -> list[str]:
    """Each path named on a line of its own beginning `MEDIA:`, in order, once each."""
    paths: list[str] = []
    fence: Fence | None = None
    for line in text.splitlines():
        fence, is_fence = _fenced(fence, line)
        if is_fence or fence or not line.startswith(_PREFIX):
            continue
        named = line.removeprefix(_PREFIX).strip()
        at_root = folder == TOP and named.startswith("~/") and "/" not in named[2:]
        if not at_root and is_mac_path(named, moved_folders):
            continue
        old_folder = OLD_TASK_FOLDER.match(named)
        if task_digest and old_folder and old_folder.group(1) != task_digest:
            continue
        path = normal_path(named, folder=folder)
        if path and path not in paths:
            paths.append(path)
    return paths


def is_mac_path(path: str, moved_folders: Collection[str] = ()) -> bool:
    """A path on the user's Mac as Atlas's Mac file tools spell it, not the cloud computer's:
    a `~/` path into one of the home folder's own folders, or into one of `moved_folders`, is
    the cloud computer's."""
    return (path.startswith("~/") and not in_home_folder(path, moved_folders)) or path.startswith(
        "/Volumes/"
    )


def _fenced(fence: Fence | None, line: str) -> tuple[Fence | None, bool]:
    found = _FENCE.match(line)
    if not found:
        return fence, False
    run, rest = found.group(1), found.group(2)
    if fence is None:
        # A backtick fence's info string can't hold a backtick; such a line isn't a fence.
        if run[0] == "`" and "`" in rest:
            return None, False
        return (run[0], len(run)), True
    if run[0] == fence[0] and len(run) >= fence[1] and not rest.strip():
        return None, True
    return fence, False
