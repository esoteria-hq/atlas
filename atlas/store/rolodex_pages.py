"""The Rolodex's folder: a git repo of markdown pages Atlas writes, and the only way into it."""

import datetime
import hashlib
import os
import re
import sqlite3
import subprocess
import sys
from collections.abc import Collection, Generator, Mapping, Sequence
from contextlib import closing, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from atlas import config, paths
from atlas.store import db
from atlas.store import rolodex_deal_pages as deal_pages
from atlas.store import rolodex_forgotten as forgotten
from atlas.store import rolodex_page_checks as page_checks
from atlas.store import rolodex_page_index as page_index
from atlas.store import rolodex_touch_section as touch_section
from atlas.store.rolodex_index_lines import index_lines
from atlas.store.rolodex_lock import one_change_at_a_time
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_rules_shipped import SHIPPED_BEFORE
from atlas.store.rolodex_top_block import (
    FOLDERS,
    RAW_PATH,
    TopBlock,
    TopBlockProblem,
    is_page_path,
    normal_handle,
    parse_top_block,
    source_problems,
)

RULES = "RULES.md"
INDEX = "index.md"
LOG = "log.md"
# A file's name is 255 bytes at most on the user's disk, and `_put` writes each as <name>.writing.
_LONGEST_NAME = 255 - len(".writing")
_FIRST_INDEX = "# Rolodex\n\n## People\n\n## Companies\n\n## Groups\n"
_FIRST_LOG = "# Log\n"
BY = "By"
USERS_WORD = "Users-Word"
ASK = "Ask"
READING = "Reading"
UNSHOWN = "Unshown: yes"
# Git keeps a branch loose or in packed-refs; either way the repo has its first commit.
_STARTED = ("refs/heads/main", "packed-refs")
_GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Atlas",
    "GIT_AUTHOR_EMAIL": "atlas@localhost",
    "GIT_COMMITTER_NAME": "Atlas",
    "GIT_COMMITTER_EMAIL": "atlas@localhost",
    "GIT_TERMINAL_PROMPT": "0",
}


@dataclass(frozen=True)
class Change:
    """One file a change writes: `text` None deletes it; `base` is the version it was read at, None
    for a file that must not exist yet."""

    path: str
    text: str | None
    base: str | None = None


@dataclass(frozen=True)
class Page:
    path: str
    text: str
    version: str
    top: TopBlock | None


@dataclass(frozen=True)
class Commit:
    id: str
    at: str
    by: str
    why: str
    paths: tuple[str, ...]
    users_word: str | None = None


class Refused(Exception):
    """A change the guardrails turned away, with why in words the model acts on; `to_user` says it
    to the user, for a refusal they can meet themselves (History's Undo)."""

    def __init__(self, why: str, *, to_user: str | None = None) -> None:
        super().__init__(why)
        self.to_user = to_user


def edit_day(now: float) -> datetime.date:
    """The day `now` falls on in the user's configured time zone (or this computer's when unset),
    which dates an edited page's `updated`."""
    return datetime.datetime.fromtimestamp(now, config.rep_timezone()).date()


def ensure_folder() -> Path:
    """The folder, made on first use with RULES.md, index.md and log.md as its first commit, and
    made so again when a stop left it without that commit."""
    folder = paths.rolodex_dir()
    # A held copy is a git worktree, whose `.git` is a file naming the Rolodex's repo.
    if (folder / ".git").is_file() or any((folder / ".git" / ref).is_file() for ref in _STARTED):
        return folder
    with one_change_at_a_time():
        if any((folder / ".git" / ref).is_file() for ref in _STARTED):
            return folder
        for sub in ("people", "companies", "groups", "raw"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        git(folder, "init", "-q", "-b", "main")
        (folder / RULES).write_text(first_rules(), encoding="utf-8", newline="\n")
        (folder / INDEX).write_text(_FIRST_INDEX, encoding="utf-8", newline="\n")
        (folder / LOG).write_text(_FIRST_LOG, encoding="utf-8", newline="\n")
        git(folder, "add", "--", RULES, INDEX, LOG)
        _commit(folder, by="atlas", why="Rolodex started", marks={})
    return folder


def first_rules() -> str:
    return (Path(__file__).parent / "rolodex_rules.md").read_text(encoding="utf-8")


def upgrade_rules() -> bool:
    """Give a folder whose RULES.md is one Atlas shipped before the rules it ships now; whether
    it did. Raises Refused when RULES.md changed under it, so the caller tries again."""
    rules = read(RULES)
    if rules is None or rules.version not in SHIPPED_BEFORE:
        return False
    write(
        [Change(RULES, first_rules(), rules.version)],
        by="atlas",
        why="RULES.md updated to the rules Atlas ships now",
    )
    return True


def version_of(text: str) -> str:
    """A file's version: git's blob id of its text, so History and a read agree."""
    data = text.encode("utf-8")
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def made() -> bool:
    """Whether the folder exists yet: reads find nothing until the first change makes it."""
    return (paths.rolodex_dir() / ".git").exists()


def read(path: str) -> Page | None:
    """The file at `path` in the folder as it stands, or None when there is none (nor a folder)."""
    allowed(path)
    if not made():
        return None
    folder = paths.rolodex_dir()
    text = text_in(folder, path)
    if text is None:
        return None
    top = None
    if is_page_path(path):
        try:
            top = parse_top_block(text, path)
        except TopBlockProblem:
            top = None
    return Page(path, text, version_of(text), top)


def write(
    changes: Sequence[Change],
    *,
    by: str,
    why: str,
    users_word: str | None = None,
    touches: bool = False,
    from_code: bool = False,
    ask: str | None = None,
    undoing: Collection[int] | None = None,
    reading: str | None = None,
    in_history: bool = True,
) -> Commit:
    """Check every change, then write them all as one commit; raises Refused, writing nothing.
    A text's line ends are written as `\n`, so a file's version is git's.

    `users_word`: the user's own words allowing a change to Left out or labels, checked by the
    caller. `ask`: the user's ask this commit is part of, undone whole. A page keeps its Touches
    section unless `touches`. `from_code` skips the Uncertainties and quote checks, for a page code
    verified itself or an undo. `undoing`: the forgotten marks this undo lifts, and the only ones.
    History leaves out a change not `in_history`.
    """
    _given(changes, why=why, users_word=users_word, ask=ask)
    changes = [_unix_lines(change) for change in changes]
    folder = ensure_folder()
    with one_change_at_a_time():
        index = _current_index(folder)
        try:
            changes, lifted = _prepared(
                folder,
                index,
                changes,
                users_word,
                touches=touches,
                from_code=from_code,
                undoing=undoing,
            )
            for change in changes:
                _put(folder, change)
            git(folder, "add", "-A", "--", *(c.path for c in changes))
            if not git(folder, "diff", "--cached", "--name-only").strip():
                raise Refused("nothing changed: the files already say this")
            marks = {USERS_WORD: users_word and " ".join(users_word.split()), ASK: ask}
            marks[READING] = reading
            commit_id = _commit(folder, by=by, why=why, marks=marks, shown=in_history)
            page_index.refresh(index, folder, [c.path for c in changes], commit_id)
            if lifted:
                with closing(db.open_database()) as database:
                    forgotten.lift(database, lifted)
        finally:
            index.close()
    return Commit(
        commit_id,
        _commit_time(folder, commit_id),
        by,
        why,
        tuple(c.path for c in changes),
        users_word,
    )


def check(changes: Sequence[Change], *, why: str, users_word: str | None = None) -> None:
    """Every check `write` would make, writing nothing: raises Refused as that write would. A later
    change to the folder can still refuse it."""
    _given(changes, why=why, users_word=users_word, ask=None)
    changes = [_unix_lines(change) for change in changes]
    folder = ensure_folder()
    with one_change_at_a_time():
        index = _current_index(folder)
        try:
            _prepared(folder, index, changes, users_word, touches=False, from_code=False)
        finally:
            index.close()


def _given(changes: Sequence[Change], *, why: str, users_word: str | None, ask: str | None) -> None:
    if not changes:
        raise Refused("a change writes at least one file")
    if len({c.path for c in changes}) != len(changes):
        raise Refused("a change names each file once")
    for change in changes:
        allowed(change.path)
        _can_be_kept(change.path, change.text)
    for what, words in (("why", why), ("users_word", users_word), ("ask", ask)):
        _can_be_kept(what, words, by_git=True)


def _prepared(
    folder: Path,
    index: sqlite3.Connection,
    changes: Sequence[Change],
    users_word: str | None,
    *,
    touches: bool,
    from_code: bool,
    undoing: Collection[int] | None = None,
) -> tuple[list[Change], list[int]]:
    tops = _checked(folder, changes, users_word)
    written = {change.path: change.text for change in changes}
    if problems := deal_pages.entry_problems(
        tops, lambda p: written[p] if p in written else text_in(folder, p), partial(text_in, folder)
    ):
        raise Refused("; ".join(problems))
    _one_handle_one_page(index, tops)
    lifted = _not_forgotten(folder, index, changes, tops, users_word, undoing)
    if not from_code:
        _words_checked(folder, changes, users_word)
    if not touches:
        changes = [_keeping_touches(folder, change) for change in changes]
    return _index_following(folder, changes), lifted


def changed_by(reading: str) -> set[str]:
    if not made():
        return set()
    said = f"--grep=^{READING}: {re.escape(reading)}$"
    return set(git(paths.rolodex_dir(), "log", said, "--name-only", "--format=").split())


def head() -> str | None:
    """The folder's newest change, which every change moves; None before the folder is made."""
    folder = paths.rolodex_dir()
    return _head(folder) if (folder / ".git").exists() else None


def search(words: str, limit: int = 20) -> page_index.Found:
    if not _readable():
        return page_index.Found([], every_word=True)
    with _index() as index:
        return page_index.search(index, words, limit)


def listed(kind: str | None = None) -> list[IndexedPage]:
    """Every page's top block from the index, by name; `kind` (person, company or group) for one
    kind."""
    if not _readable():
        return []
    with _index() as index:
        return page_index.indexed_pages(index, kind)


def documents(limit: int = 500) -> list[page_index.PageDocument]:
    """Up to `limit` most recently updated Rolodex pages with their indexed body text."""
    if not _readable():
        return []
    with _index() as index:
        return page_index.page_documents(index, limit=limit)


def documents_at(paths: Collection[str]) -> list[page_index.PageDocument]:
    """The Rolodex pages at `paths` that are there now, with their indexed body text."""
    if not _readable() or not paths:
        return []
    with _index() as index:
        return page_index.documents_at(index, paths)


def person_names(handles: Collection[str]) -> dict[str, str]:
    """The name on the person page holding each of `handles` (each as `normal_handle` gives it),
    by the handle."""
    if not _readable() or not handles:
        return {}
    with _index() as index:
        return page_index.person_names(index, handles)


def indexed(path: str) -> IndexedPage | None:
    return indexed_at([path]).get(path)


def indexed_at(paths: Collection[str]) -> dict[str, IndexedPage]:
    if not _readable() or not paths:
        return {}
    with _index() as index:
        return page_index.pages_at(index, paths)


def page_for_handle(handle: str) -> str | None:
    """The page holding `handle` (an email, phone, slack:, whatsapp: or linkedin: handle)."""
    if not _readable():
        return None
    with _index() as index:
        found = page_index.page_for_handle(index, normal_handle(handle))
    return found[0] if found else None


def links(path: str) -> tuple[list[str], list[str]]:
    """The pages `path` links to, and the pages linking to it."""
    if not _readable():
        return [], []
    with _index() as index:
        return page_index.links_from(index, path), page_index.links_to(index, path)


def ties() -> dict[str, set[str]]:
    """Each page and the pages it is linked with, either way."""
    if not _readable():
        return {}
    with _index() as index:
        found: dict[str, set[str]] = {}
        for a, b in page_index.all_links(index):
            found.setdefault(a, set()).add(b)
            found.setdefault(b, set()).add(a)
    return found


def _index_following(folder: Path, changes: Sequence[Change]) -> list[Change]:
    gone = {change.path for change in changes if change.text is None and is_page_path(change.path)}
    written = next((change for change in changes if change.path == INDEX), None)
    text = text_in(folder, INDEX) if written is None else written.text
    if not gone or text is None:
        return list(changes)
    kept = "".join(line for line, page in index_lines(text) if page not in gone)
    if kept == text:
        return list(changes)
    if written is None:
        return [*changes, Change(INDEX, kept, version_of(text))]
    return [Change(INDEX, kept, c.base) if c.path == INDEX else c for c in changes]


def rebuild_index() -> None:
    folder = ensure_folder()
    with one_change_at_a_time():
        index = page_index.open_index(paths.rolodex_index())
        try:
            page_index.rebuild(index, folder, _head(folder))
        finally:
            index.close()


_ONE_READ: ContextVar[sqlite3.Connection | None] = ContextVar("rolodex_one_read", default=None)


@contextmanager
def one_read() -> Generator[None]:
    """Every Rolodex read inside shares one open, current index. Reads only: a change inside still
    takes the lock itself, and a read after it may not see it."""
    if _ONE_READ.get() is not None or not made():
        yield
        return
    folder = ensure_folder()
    with one_change_at_a_time():
        index = _current_index(folder)
    held = _ONE_READ.set(index)
    try:
        yield
    finally:
        _ONE_READ.reset(held)
        index.close()


def _readable() -> bool:
    return _ONE_READ.get() is not None or made()


@contextmanager
def _index() -> Generator[sqlite3.Connection]:
    if (shared := _ONE_READ.get()) is not None:
        yield shared
        return
    folder = ensure_folder()
    with one_change_at_a_time():
        index = _current_index(folder)
    try:
        yield index
    finally:
        index.close()


def _current_index(folder: Path) -> sqlite3.Connection:
    index = page_index.open_index(paths.rolodex_index())
    head = _head(folder)
    if page_index.indexed_head(index) != (head or ""):
        page_index.rebuild(index, folder, head)
    return index


def _checked(
    folder: Path, changes: Sequence[Change], users_word: str | None
) -> dict[str, TopBlock | None]:
    tops: dict[str, TopBlock | None] = {}
    left_out: dict[str, TopBlock] = {}
    for change in changes:
        existing = text_in(folder, change.path)
        if change.base is None and existing is not None and change.text is None:
            raise Refused(
                f"{change.path}: a delete gives the version you read it at: read it again and"
                " redo with its version"
            )
        if change.base is None and existing is not None:
            raise Refused(f"{change.path} already exists: read it and change that version")
        if change.base is not None and existing is None:
            raise Refused(f"{change.path} is gone since you read it: read the folder again")
        if existing is not None and change.base != version_of(existing):
            raise Refused(f"{change.path} changed since you read it: read it again and redo")
        if existing is None and change.text is None:
            raise Refused(
                f"{change.path} isn't in the Rolodex, it doesn't exist: nothing to delete"
            )
        if change.text is None and change.path in (RULES, INDEX, LOG):
            raise Refused(f"{change.path} is kept, never deleted")
        if not is_page_path(change.path):
            continue
        new = _top(change)
        old = _old_top(existing, change.path)
        _protected(change.path, old, new, users_word)
        tops[change.path] = new
        if old is not None and old.left_out is not None:
            left_out[change.path] = old
    if not users_word:
        _left_out_stays(left_out, tops)
    return tops


def _words_checked(folder: Path, changes: Sequence[Change], users_word: str | None) -> None:
    written = {change.path: change.text for change in changes}

    def note(path: str) -> str | None:
        return written[path] if path in written else text_in(folder, path)

    for change in changes:
        if change.text is None:
            continue
        before = text_in(folder, change.path)
        problem = page_checks.scrubbed_problem(change.path, change.text, before)
        problem = problem or page_checks.hidden_problem(
            change.path, change.text, before, users_word
        )
        if not problem and not is_page_path(change.path):
            continue
        problem = problem or page_checks.uncertainties_problem(change.path, change.text, before)
        if problem:
            raise Refused(problem)
        problems = page_checks.quote_problems(change.path, change.text, before, note)
        problems += page_checks.glance_problems(change.path, change.text, before, note)
        if problems:
            raise Refused("; ".join(problems))


def _top(change: Change) -> TopBlock | None:
    if change.text is None:
        return None
    try:
        top = parse_top_block(change.text, change.path)
    except TopBlockProblem as problem:
        raise Refused(f"{change.path}: {problem}") from problem
    if problems := source_problems(top):
        raise Refused(f"{change.path}: {'; '.join(problems)}")
    return top


def _old_top(existing: str | None, path: str) -> TopBlock | None:
    if existing is None:
        return None
    try:
        return parse_top_block(existing, path)
    except TopBlockProblem:
        return None


def _protected(
    path: str, old: TopBlock | None, new: TopBlock | None, users_word: str | None
) -> None:
    if users_word:
        return
    was_left_out = old.left_out if old else None
    now_left_out = new.left_out if new else None
    if (
        old is not None
        and was_left_out is not None
        and new is not None
        and new.fields.get("left_out") != old.fields.get("left_out")
    ):
        raise Refused(
            f"{path} is Left out ({was_left_out}): only the user's own words change that;"
            " keep left_out as it is"
        )
    if now_left_out == "user" and was_left_out is None:
        raise Refused(f"{path}: Left out by the user needs the user's own words")
    if (old.labels if old else ()) != (new.labels if new else ()):
        raise Refused(f"{path}: labels are the user's own; change them only on their words")


def _left_out_stays(left_out: dict[str, TopBlock], tops: dict[str, TopBlock | None]) -> None:
    for path, old in left_out.items():
        if tops.get(path) is None and not old.handles:
            raise Refused(f"{path} is Left out: only the user's own words delete it")
        for handle in old.handles:
            holders = [top for top in tops.values() if top is not None and handle in top.handles]
            if not any(top.left_out is not None for top in holders):
                raise Refused(
                    f"{handle} is Left out on {path}: keep it there, or move it only to a page"
                    " that is Left out too, in the same change"
                )


def _one_handle_one_page(index: sqlite3.Connection, tops: dict[str, TopBlock | None]) -> None:
    holder: dict[str, str] = {}
    for path, top in tops.items():
        for handle in top.handles if top else ():
            if handle in holder:
                raise Refused(f"{handle} is on both {holder[handle]} and {path}: one page each")
            holder[handle] = path
    for handle, path in holder.items():
        others = [p for p in page_index.page_for_handle(index, handle) if p not in tops]
        if others:
            page = page_index.indexed_page(index, others[0])
            whose = f"{page.name}'s page" if page else "Another page"
            raise Refused(
                f"{handle} is already on {others[0]}: one handle is one person. If {path} is"
                f" that person, write on {others[0]}; if they are one, merge them in one change"
                f" (remove it there)",
                to_user=f"{whose} holds {handle} now, and it can be on one page only.",
            )


def _not_forgotten(
    folder: Path,
    index: sqlite3.Connection,
    changes: Sequence[Change],
    tops: dict[str, TopBlock | None],
    users_word: str | None,
    undoing: Collection[int] | None,
) -> list[int]:
    """Refuse what would bring back a person, company or line the user said to forget
    (docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md)."""
    lifted: list[int] = []
    with closing(db.open_database()) as database:
        for change in changes:
            top = tops.get(change.path)
            if change.text is None or (top and forgotten.only_left_out(top, change.text)):
                continue
            before = text_in(folder, change.path)
            if top is not None:
                was = forgotten.top_of(change.path, before)
                back = forgotten.brought_back(database, top, _kept(index, top), was)
                refused = forgotten.unasked(database, back.refused, users_word)
                if refused := [mark for mark in refused if mark not in (undoing or ())]:
                    name = forgotten.name_of(database, refused)
                    raise Refused(
                        f"The user said to forget {name}: Atlas keeps no page on them, from any"
                        " source, until the user asks for one in their own words. Write nothing"
                        " about them.",
                        to_user=f"You said to forget {name}, so Atlas keeps no page on them"
                        " until you ask for one in chat.",
                    )
                lifted += forgotten.asked(database, back.lifted, users_word)
            words = forgotten.words_brought_back(database, change.path, change.text, before)
            named = forgotten.people_named(database, index, change.path, change.text, before)
            refused = forgotten.unasked(database, (*words, *named), users_word)
            if refused := [mark for mark in refused if mark not in (undoing or ())]:
                name = forgotten.name_of(database, refused)
                raise Refused(
                    f"The user said to forget {name}: Atlas writes it in no file of the Rolodex"
                    f" ({change.path} holds it), from any source, until the user asks for it in"
                    " their own words. Write the rest without it.",
                    to_user=f"You said to forget {name}, and undoing that change would write it"
                    " back.",
                )
            lifted += words if users_word else ()
    return list(undoing) if undoing is not None else lifted


def _kept(index: sqlite3.Connection, top: TopBlock) -> list[str]:
    if top.kind == "person":
        return [h for h in top.handles if page_index.page_for_handle(index, h)]
    held = {
        domain
        for page in page_index.indexed_pages(index, "company")
        for domain in forgotten.domains(page.top)
    }
    return [domain for domain in forgotten.identity(top) if domain in held]


def allowed(path: str) -> None:
    if not (path in (RULES, INDEX, LOG) or is_page_path(path) or RAW_PATH.fullmatch(path)):
        raise Refused(
            f"{path!r} is not a Rolodex file: {', '.join(f'{f}/<slug>.md' for f in FOLDERS)},"
            " raw/<yyyy>/<mm>/<id>.md, RULES.md, index.md or log.md (slugs: a-z, 0-9 and -)"
        )
    if len(Path(path).stem) > _LONGEST_NAME:
        raise Refused(
            f"{path[:40]}… is too long a name for a Rolodex file: at most {_LONGEST_NAME}"
            " characters before .md"
        )


def _can_be_kept(what: str, words: str | None, *, by_git: bool = False) -> None:
    """Refuse a lone surrogate, which UTF-8 can't encode, and a NUL in a commit's words, which git
    can't carry."""
    try:
        (words or "").encode("utf-8")
    except UnicodeEncodeError as error:
        raise Refused(
            f"{what} holds {error.object[error.start]!r}, half of a character (an emoji cut in"
            " two), which can't be saved: write it whole or leave it out"
        ) from error
    if by_git and "\0" in (words or ""):
        raise Refused(f"{what} holds a NUL character, which can't be saved: leave it out")


def _keeping_touches(folder: Path, change: Change) -> Change:
    if change.text is None or not touch_section.has_touches(change.path):
        return change
    _, kept = touch_section.split(text_in(folder, change.path) or "")
    body, _ = touch_section.split(change.text)
    return Change(change.path, touch_section.joined(body, kept), change.base)


def _unix_lines(change: Change) -> Change:
    if change.text is None or "\r" not in change.text:
        return change
    text = change.text.replace("\r\n", "\n").replace("\r", "\n")
    return Change(change.path, text, change.base)


def _put(folder: Path, change: Change) -> None:
    file = folder / change.path
    if change.text is None:
        file.unlink()
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_suffix(".writing")
    temporary.write_text(change.text, encoding="utf-8", newline="\n")
    temporary.replace(file)


def text_in(folder: Path, path: str) -> str | None:
    """The file's text as git keeps it: carriage returns and all, which `read_text` would drop."""
    file = folder / path
    return file.read_bytes().decode("utf-8") if file.is_file() else None


def _commit(
    folder: Path, *, by: str, why: str, marks: Mapping[str, str | None], shown: bool = True
) -> str:
    message = why.strip().replace("\n", " ") or "change"
    trailers = [f"{BY}: {by}", *(f"{key}: {value}" for key, value in marks.items() if value)]
    if not shown:
        trailers.append(UNSHOWN)
    git(folder, "commit", "-q", "--allow-empty-message", "-m", message, "-m", "\n".join(trailers))
    return git(folder, "rev-parse", "HEAD").strip()


def _commit_time(folder: Path, commit_id: str) -> str:
    return git(folder, "show", "-s", "--format=%aI", commit_id).strip()


def _head(folder: Path) -> str | None:
    seen = _what_git_reads_for_head(folder)
    kept = _HEADS.get(folder)
    if seen is not None and kept is not None and kept[0] == seen:
        return kept[1]
    try:
        head = git(folder, "rev-parse", "--verify", "-q", "HEAD").strip() or None
    except subprocess.CalledProcessError:
        head = None
    if seen is not None:
        _HEADS[folder] = (seen, head)
    return head


type _Stat = tuple[int, int, int] | None
_HEADS: dict[Path, tuple[tuple[_Stat, _Stat, _Stat], str | None]] = {}


def _what_git_reads_for_head(folder: Path) -> tuple[_Stat, _Stat, _Stat] | None:
    """The files `git rev-parse HEAD` reads, as they stand; None when HEAD names no branch here.

    Taken before git runs, so a commit landing meanwhile makes the next ask run git again."""
    dot_git = folder / ".git"
    try:
        named_at = _stat(dot_git / "HEAD")
        named = (dot_git / "HEAD").read_text(encoding="utf-8")
        if named_at is None or not named.startswith("ref: refs/"):
            return None
        branch = _stat(dot_git / named.removeprefix("ref: ").strip())
        return named_at, branch, _stat(dot_git / "packed-refs")
    except (OSError, UnicodeDecodeError):
        return None


def _stat(file: Path) -> _Stat:
    try:
        at = file.stat()
    except FileNotFoundError:
        return None
    return at.st_ino, at.st_mtime_ns, at.st_size


def git(folder: Path, *args: str) -> str:
    """Run git in the folder with no global or system config; its output."""
    return git_bytes(folder, *args).decode("utf-8")


def git_bytes(folder: Path, *args: str, given: bytes | None = None) -> bytes:
    win_env = {name: os.environ[name] for name in paths.windows_own() if name in os.environ}
    flags = int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if sys.platform == "win32" else 0
    result = subprocess.run(
        # Git for Windows refuses a path past 260 characters without core.longpaths.
        [paths.program("git"), "-c", "core.longpaths=true", "-C", str(folder), *args],
        input=given,
        capture_output=True,
        check=True,
        env={"PATH": paths.PROGRAMS, **win_env, **_GIT_ENV},
        creationflags=flags,
    )
    return result.stdout


def commit_all(folder: Path, *, by: str, why: str) -> str:
    """Commit everything changed in the folder as one change of `by`'s; its id. The caller holds
    `one_change_at_a_time`."""
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "--allow-empty", "-m", why, "-m", f"{BY}: {by}")
    return git(folder, "rev-parse", "HEAD").strip()
