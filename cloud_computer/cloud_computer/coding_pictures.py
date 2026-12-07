"""The pictures a coding job saved in its repository's `atlas-artifacts/` that its turns'
summaries named, and the order they were saved in. The desktop's coding jobs
(desktop/src/main/coding-jobs/progress.ts) match names the same way: both pass
tests/picture_names.json.

Only the standard library, so the engine's stand-in cloud computer
(tests/fakes/fake_coding_jobs.py) loads this file as it is."""

import os
import re
from collections.abc import Iterable
from pathlib import Path

ARTIFACTS = "atlas-artifacts"
_NAME_GOES_ON_BEFORE = re.compile(r"[\w./-]")
_NAME_GOES_ON_AFTER = re.compile(r"[\w/-]|\.[\w-]")


def names(summary: str, name: str) -> bool:
    """Whether `summary` names the file `name` whole: bare, or at the end of a path into
    `atlas-artifacts/`, never inside a longer name (`banana.png`, `a.png.bak`) or another
    folder's path. A sentence's last full stop ends a name."""
    at = summary.find(name)
    while at != -1:
        before, after = summary[:at], summary[at + len(name) :]
        starts = (
            not before
            or before.endswith(f"{ARTIFACTS}/")
            or not _NAME_GOES_ON_BEFORE.fullmatch(before[-1])
        )
        if starts and not _NAME_GOES_ON_AFTER.match(after):
            return True
        at = summary.find(name, at + 1)
    return False


def named_in(repository: Path, summary: str, named: list[str]) -> list[str]:
    """`named`, then each file in the repository's `atlas-artifacts/` a turn's `summary` names
    that `named` doesn't yet."""
    folder = repository / ARTIFACTS
    if folder.is_symlink() or not folder.is_dir():
        return named
    return [
        *named,
        *(each for each in os.listdir(folder) if each not in named and names(summary, each)),
    ]


def saved_order(folder: Path, listed: Iterable[str]) -> list[Path]:
    """The files `listed` in `folder` still there, oldest first by when each was last saved,
    then by name; a link is not followed."""
    found: list[tuple[int, str]] = []
    for name in listed:
        try:
            found.append((os.lstat(folder / name).st_mtime_ns, name))
        except OSError:
            continue
    return [folder / name for _, name in sorted(found)]
