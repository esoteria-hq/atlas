"""The Rolodex folder's History and undo: its commits newest first, the ask a change belongs to,
and a new commit putting back what one change (with every other change of its ask) did, refused
when a file changed after it outside that ask; what code alone keeps on a page never holds an undo
up (`rolodex_undo`). An undo of a page the user's word deleted lifts the mark that delete left,
and no other (docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md). Each refusal says why
to the model, and to the user, who meets it in History (.scratch/rolodex-wiki/spec.md, The
folder)."""

import re
import subprocess
from contextlib import closing
from pathlib import Path

from atlas import paths
from atlas.store import db, rolodex_forgotten, rolodex_undo
from atlas.store.rolodex_pages import (
    ASK,
    BY,
    INDEX,
    LOG,
    RULES,
    UNSHOWN,
    USERS_WORD,
    Change,
    Commit,
    Refused,
    allowed,
    ensure_folder,
    git,
    made,
    text_in,
    version_of,
    write,
)
from atlas.store.rolodex_top_block import is_page_path

# An undo of a change History doesn't hold, said to the user.
_NO_SUCH_CHANGE = "That change isn't one Atlas can undo."
# The files that are no page, as the user knows them.
_FILES_SAID = {
    RULES: "Your Rolodex's rules",
    INDEX: "Your Rolodex's index",
    LOG: "Your Rolodex's log",
}


def history(path: str | None = None, limit: int = 50) -> list[Commit]:
    """The folder's commits, newest first, but those History leaves out (`write(in_history=)`);
    with `path`, only those that changed it."""
    if path is not None:
        allowed(path)
    if not made():
        return []
    folder = paths.rolodex_dir()
    args = [
        "log",
        f"-n{limit}",
        "--invert-grep",
        f"--grep=^{UNSHOWN}$",
        "--name-only",
        f"--format=%x1e%H%x1f%aI%x1f%s%x1f%(trailers:key={BY},valueonly,separator=)"
        f"%x1f%(trailers:key={USERS_WORD},valueonly,separator=)",
    ]
    if path is not None:
        args += ["--", path]
    try:
        found = git(folder, *args)
    except subprocess.CalledProcessError:
        # A forget swapped its rewritten repo in while git read this one (issue 05); the swap
        # is one step, so reading again reads the new repo whole.
        found = git(folder, *args)
    commits: list[Commit] = []
    for record in found.split("\x1e")[1:]:
        head, _, names = record.partition("\n")
        commit_id, at, why, by, users_word = head.split("\x1f")
        files = tuple(n for n in names.splitlines() if n.strip())
        commits.append(
            Commit(commit_id, at, by.strip() or "atlas", why, files, users_word.strip() or None)
        )
    return commits


def undo(commit_id: str, *, by: str, why: str, users_word: str | None = None) -> Commit:
    """Put every file `commit_id` changed back as it was before it, as a new commit; with every
    other commit of the same ask (`write(ask=)`), so a change the user asked for that wrote its
    pages one at a time is undone whole.

    Refused when any of those files changed after it outside that ask: the undo would lose the
    later change. What code alone keeps on a page (`rolodex_undo`) is no such change: the page
    keeps the Touches it has now, and gets the overview it had before until code writes the next.
    A page those commits deleted on the user's word comes back with the mark that left lifted
    (`rolodex_forgotten.left_by`); a mark anything else left refuses it as any write.
    """
    folder = ensure_folder()
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit_id):
        raise Refused(f"{commit_id!r} is not a change in History", to_user=_NO_SUCH_CHANGE)
    try:
        full = git(folder, "rev-parse", "--verify", f"{commit_id}^{{commit}}").strip()
        git(folder, "rev-parse", "--verify", f"{full}^")
    except subprocess.CalledProcessError as error:
        raise Refused(
            f"{commit_id} is not a change that can be undone", to_user=_NO_SUCH_CHANGE
        ) from error
    group = _same_ask(folder, full)
    changed_by: dict[str, list[str]] = {}
    for each in group:
        for name in git(folder, "show", "--name-only", "--format=", each).split():
            changed_by.setdefault(name, []).append(each)
    changes: list[Change] = []
    deleted: list[rolodex_forgotten.Forgotten] = []
    for name, commits in changed_by.items():
        now = text_in(folder, name)
        left = [_at(folder, each, name) for each in commits]
        found = [*(_at(folder, f"{each}^", name) for each in commits[1:]), now]
        before = _at(folder, f"{commits[0]}^", name)
        if is_page_path(name):
            deleted += [
                page
                for was, after in zip([before, *found[:-1]], left, strict=True)
                if after is None
                and was is not None
                and (page := rolodex_forgotten.of_page(was, name))
            ]
        if name == INDEX and now is not None and before is not None:
            entries = rolodex_undo.index_entries([before, *found[:-1]], left)
            later = rolodex_undo.index_changed_by_others(entries, left, found)
            before = rolodex_undo.index_put_back(now, before, entries)
        else:
            later = rolodex_undo.changed_by_others(name, left, found)
        if later:
            raise Refused(
                f"{name} changed after {commit_id[:7]}: undo the later change first",
                to_user=f"{_said(name, now, before)} changed after it. Undo the later change"
                " first.",
            )
        if now == before:
            continue
        changes.append(Change(name, before, None if now is None else version_of(now)))
    if not changes:
        raise Refused(
            f"{commit_id[:7]} changed nothing that is still there to undo",
            to_user="Nothing that change did is still there to undo.",
        )
    with closing(db.open_database()) as database:
        undoing = rolodex_forgotten.left_by(database, deleted)
    return write(changes, by=by, why=why, users_word=users_word, from_code=True, undoing=undoing)


def _said(path: str, *texts: str | None) -> str:
    """The file at `path` as the user knows it: a page by its name, any other by what it is."""
    for text in texts:
        if top := rolodex_forgotten.top_of(path, text):
            return top.name
    return _FILES_SAID.get(path, "A page it changed" if is_page_path(path) else "A source note")


def ask_of(commit_id: str) -> str | None:
    """The user's ask a change in History belongs to (`write(ask=)`: the task of their chat or
    Compose run); None for a change no ask made, or no such change."""
    if not made() or not re.fullmatch(r"[0-9a-f]{7,40}", commit_id):
        return None
    try:
        return _ask_of(paths.rolodex_dir(), commit_id) or None
    except subprocess.CalledProcessError:
        return None


def _ask_of(folder: Path, commit_id: str) -> str:
    return git(
        folder, "show", "-s", f"--format=%(trailers:key={ASK},valueonly,separator=)", commit_id
    ).strip()


def _same_ask(folder: Path, commit_id: str) -> list[str]:
    """`commit_id` and every other commit of its ask, oldest first; only itself when it names
    none."""
    ask = _ask_of(folder, commit_id)
    if not ask:
        return [commit_id]
    found = git(
        folder, "log", "--reverse", f"--format=%H%x1f%(trailers:key={ASK},valueonly,separator=)"
    )
    return [
        each
        for each, _, said in (line.partition("\x1f") for line in found.splitlines())
        if said.strip() == ask
    ]


def _at(folder: Path, commit_id: str, path: str) -> str | None:
    try:
        return git(folder, "show", f"{commit_id}:{path}")
    except subprocess.CalledProcessError:
        return None
