"""The Rolodex folder's History and undo. An undo lifts only the mark its own delete left
(docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md)."""

import re
import subprocess
from collections.abc import Mapping, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any, cast

import yaml

from atlas import paths
from atlas.store import db, rolodex_forgotten, rolodex_undo
from atlas.store import rolodex_deal_pages as deal_pages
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
    git_bytes,
    made,
    text_in,
    version_of,
    write,
)
from atlas.store.rolodex_top_block import is_page_path, split_page, top_fields

_NO_SUCH_CHANGE = "That change isn't one Atlas can undo."
_FILES_SAID = {
    RULES: "Your Rolodex's rules",
    INDEX: "Your Rolodex's index",
    LOG: "Your Rolodex's log",
}


def history(path: str | None = None, limit: int = 50) -> list[Commit]:
    """The folder's commits newest first, but those History leaves out; with `path`, only those that
    changed it, and for a deal page also those that changed its deal's entry on its company page."""
    if path is not None:
        allowed(path)
    if not made():
        return []
    folder = paths.rolodex_dir()
    if path is not None and (watched := _deal_on_page(folder, path)) is not None:
        return _deal_changes(folder, path, *watched, limit)
    return _commits(folder, path, limit)


def _deal_on_page(folder: Path, path: str) -> tuple[str, str] | None:
    text = text_in(folder, path)
    fields = _fields(text) if text is not None else None
    if fields is None or fields.get("kind") != "deal":
        return None
    company, deal = fields.get("company"), fields.get("deal")
    if not isinstance(company, str) or not company:
        return None
    return f"{company.removesuffix('.md')}.md", str(deal or "").strip()


def _deal_changes(folder: Path, path: str, company: str, deal: str, limit: int) -> list[Commit]:
    commits = _commits(folder, [path, company], None)
    changed = iter(_changed(folder, commits, company, deal))
    kept: list[Commit] = []
    for commit in commits:
        written = path in commit.paths
        if written:
            kept.append(commit)
        if company in commit.paths and next(changed) and not written:
            kept.append(commit)
        if len(kept) >= limit:
            break
    return kept


def _changed(folder: Path, commits: Sequence[Commit], company: str, deal: str) -> list[bool]:
    of_company = [commit for commit in commits if company in commit.paths]
    if not of_company:
        return []
    found = git_bytes(
        folder,
        "cat-file",
        "--batch",
        given="".join(f"{commit.id}^:{company}\n" for commit in of_company).encode(),
    )
    versions = [text_in(folder, company), *_blobs(found, len(of_company))]
    blocks = [_deals_block(text) for text in versions]
    read: dict[int, tuple[object, ...] | None] = {}

    def figures(at: int) -> tuple[object, ...] | None:
        if at not in read:
            read[at] = _figures(_fields(versions[at]), deal)
        return read[at]

    changed: list[bool] = []
    for at, _ in enumerate(of_company):
        if blocks[at] is not None and blocks[at] == blocks[at + 1]:
            changed.append(False)
        else:
            changed.append(figures(at + 1) != figures(at))
    return changed


def _deals_block(text: str | None) -> str | None:
    if text is None:
        return None
    raw, _ = split_page(text)
    lines = raw.splitlines() if raw is not None else []
    for at, line in enumerate(lines):
        if line.startswith("deals:"):
            after = (
                i
                for i, each in enumerate(lines[at + 1 :], start=at + 1)
                if each.strip() and not each[:1].isspace() and not each.startswith("-")
            )
            return "\n".join(lines[at : next(after, len(lines))]).rstrip()
    return None


def _blobs(found: bytes, count: int) -> list[str | None]:
    texts: list[str | None] = []
    at = 0
    for _ in range(count):
        end = found.index(b"\n", at)
        head = found[at:end].split(b" ")
        at = end + 1
        if len(head) != 3:
            texts.append(None)
            continue
        size = int(head[2])
        texts.append(found[at : at + size].decode("utf-8"))
        at += size + 1
    return texts


def _figures(fields: Mapping[str, Any] | None, deal: str) -> tuple[object, ...] | None:
    entry = deal_pages.entry_named(fields, deal)
    if entry is None:
        return None
    amount = entry.get("amount")
    return (
        str(entry.get("stage") or ""),
        str(entry.get("crm_stage") or ""),
        float(amount) if isinstance(amount, int | float) else None,
        str(entry.get("currency") or ""),
        str(entry.get("close") or ""),
    )


def _fields(text: str | None) -> dict[str, Any] | None:
    if text is None:
        return None
    try:
        found = top_fields(split_page(text)[0] or "")
    except yaml.YAMLError:
        return None
    return cast("dict[str, Any]", found) if isinstance(found, dict) else None


def _commits(folder: Path, path: str | Sequence[str] | None, limit: int | None) -> list[Commit]:
    args = [
        "log",
        "--invert-grep",
        f"--grep=^{UNSHOWN}$",
        "--name-only",
        f"--format=%x1e%H%x1f%aI%x1f%s%x1f%(trailers:key={BY},valueonly,separator=)"
        f"%x1f%(trailers:key={USERS_WORD},valueonly,separator=)",
    ]
    if limit is not None:
        args.insert(1, f"-n{limit}")
    if path is not None:
        args += ["--", *((path,) if isinstance(path, str) else path)]
    found = _read_through_forget_swap(folder, args)
    commits: list[Commit] = []
    for record in found.split("\x1e")[1:]:
        head, _, names = record.partition("\n")
        commit_id, at, why, by, users_word = head.split("\x1f")
        files = tuple(n for n in names.splitlines() if n.strip())
        commits.append(
            Commit(commit_id, at, by.strip() or "atlas", why, files, users_word.strip() or None)
        )
    return commits


def _read_through_forget_swap(folder: Path, args: Sequence[str]) -> str:
    try:
        return git(folder, *args)
    except subprocess.CalledProcessError:
        return git(folder, *args)


def undo(commit_id: str, *, by: str, why: str, users_word: str | None = None) -> Commit:
    """Put every file `commit_id` and the rest of its ask changed back as it was, as a new commit.

    Refused when any of those files changed after it outside that ask; what code alone keeps on a
    page (`rolodex_undo`) is no such change. A page deleted on the user's word comes back with that
    mark lifted; a mark anything else left refuses it as any write.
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
    for text in texts:
        if top := rolodex_forgotten.top_of(path, text):
            return top.name
    return _FILES_SAID.get(path, "A page it changed" if is_page_path(path) else "A source note")


def undone_with(commit_id: str) -> list[str]:
    """The changes undoing `commit_id` put back: it and the rest of its ask, by full id."""
    folder = paths.rolodex_dir()
    return _same_ask(
        folder, git(folder, "rev-parse", "--verify", f"{commit_id}^{{commit}}").strip()
    )


def ask_of(commit_id: str) -> str | None:
    """The user's ask (its task) a change in History belongs to; None when no ask made it, or no
    such change."""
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
