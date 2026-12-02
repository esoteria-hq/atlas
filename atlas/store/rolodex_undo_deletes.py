"""The pages an undo would delete: those its change, with every other change of the same ask,
made, and that are still there; and what the undo leaves on each page it writes. A delete is a
destructive delete, which waits on its card however it comes (`tools.rolodex_deletes`), an undo's
as much as a write's, so the tools ask this before the undo runs."""

import re
import subprocess

from atlas import paths
from atlas.store import rolodex_history
from atlas.store import rolodex_pages as pages
from atlas.store.rolodex_top_block import is_page_path

# The commit trailer naming a change's ask (`rolodex_pages.write(ask=)`).
_ASK = "Ask"


def undo_deletes(commit_id: str) -> list[str]:
    """The person, company and group pages `rolodex_history.undo(commit_id)` would delete, oldest
    made first; none for an id that names no change."""
    return [
        path
        for path, (_first, status) in _first_changes(commit_id).items()
        if status == "A" and is_page_path(path) and pages.read(path) is not None
    ]


def undo_leaves(commit_id: str) -> dict[str, str | None]:
    """Each person, company and group page `rolodex_history.undo(commit_id)` puts back, with its
    words as the undo leaves them: as they were before the first change of its ask that changed
    the page (None: the undo deletes it). What code alone keeps (the overview, the Touches) the
    undo keeps as it is now, so this is for the ties a page's words and top block hold, not its
    exact text. None for an id that names no change."""
    folder = paths.rolodex_dir()
    leaves: dict[str, str | None] = {}
    for path, (first, _status) in _first_changes(commit_id).items():
        if not is_page_path(path):
            continue
        try:
            leaves[path] = pages.git(folder, "show", f"{first}^:{path}")
        except subprocess.CalledProcessError:
            leaves[path] = None
    return leaves


def _first_changes(commit_id: str) -> dict[str, tuple[str, str]]:
    """Each file the change `commit_id`, with every other change of its ask, changed: the first of
    those changes to change it, and how (git's status: A added, M changed, D deleted)."""
    if not pages.made() or not re.fullmatch(r"[0-9a-f]{7,40}", commit_id):
        return {}
    folder = paths.rolodex_dir()
    try:
        full = pages.git(folder, "rev-parse", "--verify", f"{commit_id}^{{commit}}").strip()
    except subprocess.CalledProcessError:
        return {}
    ask = rolodex_history.ask_of(full)
    logged = pages.git(
        folder,
        "log",
        "--reverse",
        "--name-status",
        "--no-renames",
        f"--format=%x1e%H%x1f%(trailers:key={_ASK},valueonly,separator=)",
    )
    first: dict[str, tuple[str, str]] = {}
    for record in logged.split("\x1e")[1:]:
        head, _, names = record.partition("\n")
        each, _, said = head.partition("\x1f")
        if each != full and not (ask and said.strip() == ask):
            continue
        for line in names.splitlines():
            status, _, path = line.partition("\t")
            if path.strip():
                first.setdefault(path.strip(), (each, status.strip()))
    return first
