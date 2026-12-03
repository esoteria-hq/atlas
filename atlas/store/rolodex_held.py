"""A Rolodex reading's held copy: its changes kept apart from the Rolodex until its check ends
(docs/adr/2026-11-25-a-rolodex-readings-changes-are-checked-before-they-land.md). The copy is a
git worktree of the Rolodex on a branch of its own (`held/<reading's task>`) with its own page
index; inside `held` every read and write of the Rolodex goes to it (`paths.ROLODEX_HELD`), so a
chat never sees it. `apply` lays its commits onto the Rolodex one at a time through
`rolodex_pages.write`, every guardrail checked again against the Rolodex as it is then, and
`drop` throws it away; Forget and Forget everything drop every copy first (`drop_all`)."""

import shutil
import sqlite3
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from atlas import paths
from atlas.folder_delete import delete_folder
from atlas.store import rolodex_pages as pages
from atlas.store import rolodex_readings
from atlas.store.rolodex_lock import one_change_at_a_time
from atlas.store.rolodex_pages import (
    ASK,
    BY,
    INDEX,
    LOG,
    READING,
    USERS_WORD,
    Change,
    Commit,
    Refused,
    git,
    git_bytes,
    text_in,
    version_of,
)
from atlas.store.tasks import Task

_BRANCH = "held/"
# The files whose lines two sides add are both kept when they change the same place: log.md's
# headings and index.md's lines. A page changed in the same place on both sides keeps the
# Rolodex's words.
_UNION = frozenset({LOG, INDEX})


type How = Literal["made", "changed", "deleted"]


@dataclass(frozen=True)
class FileChange:
    """One file a reading changed: its path, whether it made, changed or deleted it, and the
    change as a unified diff."""

    path: str
    how: How
    diff: str


@dataclass(frozen=True)
class Applied:
    """What applying a held copy did: the commits written onto the Rolodex; each file a change
    outside the reading changed in the same place, kept as the Rolodex had it; and each file a
    guardrail refused, left out."""

    commits: list[Commit]
    kept_real: list[str]
    refused: list[str]


def folder(reading: str) -> Path:
    """The held copy's folder: a worktree of the Rolodex."""
    return paths.rolodex_held_dir() / reading


def _index(reading: str) -> Path:
    return paths.rolodex_held_dir() / f"{reading}.db"


def _real() -> Path:
    return paths.rolodex_dir(paths.atlas_home())


def _made() -> bool:
    return (_real() / ".git").is_dir()


def readings() -> list[str]:
    """The readings (their tasks) with a held copy, by its folder: a directory listing, cheap
    enough for every pass."""
    root = paths.rolodex_held_dir()
    return sorted(each.name for each in root.iterdir() if each.is_dir()) if root.is_dir() else []


def _branches() -> list[str]:
    """The readings with a held branch, a folder or not: a copy whose folder went leaves one."""
    if not _made():
        return []
    listed = git(_real(), "branch", "--list", "--format=%(refname:short)", _BRANCH + "*")
    return [name.removeprefix(_BRANCH) for name in listed.split()]


def hold(reading: str) -> Path:
    """Make the reading's held copy from the Rolodex as it is now, with the Rolodex's index
    copied in so its first search reads no page again; one already made stays as it is."""
    real = pages.ensure_folder()
    there = folder(reading)
    with one_change_at_a_time():
        if not there.exists():
            there.parent.mkdir(parents=True, exist_ok=True)
            git(real, "worktree", "prune")
            for stray in set(_branches()) - set(readings()):
                git(real, "branch", "-D", _BRANCH + stray)
            git(real, "worktree", "add", "-q", "-b", _BRANCH + reading, str(there), "main")
            if paths.rolodex_index().is_file():
                shutil.copyfile(paths.rolodex_index(), _index(reading))
    return there


@contextmanager
def held(reading: str) -> Generator[None]:
    """Every read and write of the Rolodex inside goes to `reading`'s held copy, made first when
    it has none (a Forget dropped it, or the reading began before copies were held)."""
    if not (folder(reading) / ".git").exists():
        hold(reading)
    token = paths.ROLODEX_HELD.set((folder(reading), _index(reading)))
    try:
        yield
    finally:
        paths.ROLODEX_HELD.reset(token)


def of_run(database: sqlite3.Connection, task: Task | None) -> AbstractContextManager[None]:
    """Where a run's reads and writes of the Rolodex go: a reading's held copy for the reading and
    its check (`rolodex_readings.held_by`), the Rolodex itself for every other run."""
    reading = task and rolodex_readings.held_by(database, task.id, task.toolset)
    return nullcontext() if reading is None else held(reading)


def broken(reading: str) -> bool:
    """Whether the held copy can't be read: its folder or its branch gone, or git can't read it."""
    if not (folder(reading) / ".git").is_file():
        return True
    try:
        git(_real(), "rev-parse", "--verify", "-q", _BRANCH + reading)
        git(folder(reading), "rev-parse", "--verify", "-q", "HEAD")
    except subprocess.CalledProcessError:
        return True
    return False


def drop(reading: str) -> None:
    """Throw the held copy away, whatever state it is in: its folder, branch and index."""
    real = _real()
    with one_change_at_a_time():
        there = folder(reading)
        if there.exists() and _made():
            with suppress(subprocess.CalledProcessError):
                git(real, "worktree", "remove", "--force", str(there))
        shutil.rmtree(there, ignore_errors=True)
        if _made():
            git(real, "worktree", "prune")
            with suppress(subprocess.CalledProcessError):
                git(real, "branch", "-D", _BRANCH + reading)
        _index(reading).unlink(missing_ok=True)


def drop_all() -> None:
    """Throw every held copy away: a Forget's first step, so no copy keeps forgotten words or
    stands on history the forget writes again. A reading at work makes a fresh copy at its next
    call; its people are read again by the next reading."""
    with one_change_at_a_time():
        for reading in {*readings(), *_branches()}:
            drop(reading)
        delete_folder(paths.rolodex_held_dir())


def _fork(reading: str) -> str:
    return git(_real(), "merge-base", "main", _BRANCH + reading).strip()


def changes(reading: str) -> list[FileChange]:
    """Every file the held copy changed since it was made, in path order, each with its diff."""
    real, branch = _real(), _BRANCH + reading
    fork = _fork(reading)
    how: dict[str, How] = {"A": "made", "D": "deleted"}
    listed = git(real, "diff", "--name-status", "--no-renames", fork, branch).splitlines()
    found: list[FileChange] = []
    for line in sorted(listed, key=lambda each: each.split("\t", 1)[-1]):
        status, path = line.split("\t", 1)
        diff = git(real, "diff", "--no-color", "--no-renames", "-U2", fork, branch, "--", path)
        found.append(FileChange(path, how.get(status, "changed"), diff))
    return found


def apply(reading: str) -> Applied:
    """Lay each commit of the held copy onto the Rolodex, in order, as `write` makes changes,
    keeping who made it, its ask and its reading, then drop the copy. The lock is held
    throughout, so no reader sees part of it. Per file, a three-way merge from the file before
    that commit: a change outside the reading in the same place keeps the Rolodex's words (the
    page is read again by the next reading), log.md and index.md keep both sides' lines. A
    commit a guardrail refuses is written a file at a time, and only the files refused are left
    out (a person the user forgot meanwhile)."""
    real = _real()
    done: list[Commit] = []
    kept_real: list[str] = []
    refused: list[str] = []
    with one_change_at_a_time():
        commits = git(real, "rev-list", "--reverse", f"{_fork(reading)}..{_BRANCH + reading}")
        for each in commits.split():
            merged, clashed = _merged(real, each)
            kept_real += clashed
            if merged:
                written, left_out = _written(real, each, merged, reading)
                done += written
                refused += left_out
        drop(reading)
    return Applied(done, kept_real, refused)


def _merged(real: Path, commit: str) -> tuple[list[Change], list[str]]:
    """The changes that lay `commit` onto the Rolodex as it is now, and the files it changed
    that the Rolodex changed in the same place."""
    names = git(real, "diff-tree", "--no-commit-id", "--name-only", "--no-renames", "-r", commit)
    changes: list[Change] = []
    clashed: list[str] = []
    for name in names.split():
        base, theirs = _at(real, f"{commit}^", name), _at(real, commit, name)
        ours = text_in(real, name)
        if ours == theirs or theirs == base:
            continue
        if ours == base:
            text = theirs
        elif (text := _three_way(real, name, base, ours, theirs)) is None:
            clashed.append(name)
            continue
        changes.append(Change(name, text, None if ours is None else version_of(ours)))
    return changes, clashed


def _written(
    real: Path, commit: str, changes: list[Change], reading: str
) -> tuple[list[Commit], list[str]]:
    """Write `changes` as `commit`'s change; refused whole, a file at a time (source notes first,
    so a quote finds its note), leaving out each file refused."""
    why = git(real, "show", "-s", "--format=%s", commit).strip()
    trailers = {key: _trailer(real, commit, key) for key in (BY, USERS_WORD, ASK, READING)}

    def written(some: list[Change]) -> Commit:
        return pages.write(
            some,
            by=trailers[BY] or "atlas",
            why=why,
            users_word=trailers[USERS_WORD],
            ask=trailers[ASK],
            reading=trailers[READING] or reading,
        )

    try:
        return [written(changes)], []
    except Refused:
        if len(changes) == 1:
            return [], [changes[0].path]
    done: list[Commit] = []
    left_out: list[str] = []
    for change in sorted(changes, key=lambda c: (not c.path.startswith("raw/"), c.path)):
        try:
            done.append(written([change]))
        except Refused:
            left_out.append(change.path)
    return done, left_out


def _three_way(
    real: Path, path: str, base: str | None, ours: str | None, theirs: str | None
) -> str | None:
    """base → theirs laid onto ours; None when they change the same place, or one side made or
    deleted the file the other changed."""
    if base is None or ours is None or theirs is None:
        return None
    with tempfile.TemporaryDirectory() as scratch:
        files: list[str] = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            file = Path(scratch) / name
            file.write_bytes(text.encode("utf-8"))
            files.append(str(file))
        union = ["--union"] if path in _UNION else []
        try:
            return git_bytes(real, "merge-file", "-p", *union, *files).decode("utf-8")
        except subprocess.CalledProcessError:
            return None


def _at(real: Path, commit: str, path: str) -> str | None:
    try:
        return git_bytes(real, "show", f"{commit}:{path}").decode("utf-8")
    except subprocess.CalledProcessError:
        return None


def _trailer(real: Path, commit: str, key: str) -> str | None:
    said = git(real, "show", "-s", f"--format=%(trailers:key={key},valueonly,separator=)", commit)
    return said.strip() or None
