"""Forgetting in the Rolodex, and taking it away: what the user forgets leaves the pages and every
commit, Forget everything deletes the folder, and Export holds its files. Whoever is Left out stays
Left out (docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md), and a forget takes nothing
of anyone else
(docs/adr/2026-11-16-a-forget-takes-what-names-them-and-nothing-of-anyone-else.md)."""

import ctypes
import datetime
import errno
import os
import re
import sqlite3
import sys
import tempfile
from bisect import bisect_right
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from itertools import accumulate
from pathlib import Path
from typing import Any, cast, get_args

import yaml

from atlas import paths
from atlas.folder_delete import delete_folder
from atlas.store import (
    rolodex_envelopes,
    rolodex_forgotten,
    rolodex_held,
    rolodex_notes,
    rolodex_readings,
    rolodex_to_read,
    rolodex_uploads,
)
from atlas.store.forgetting import Forgetting, Phase, Step
from atlas.store.rolodex_carry_over import carry_over, forget_old_tables
from atlas.store.rolodex_forgotten import identity, left_out_record, only_left_out, whole_words
from atlas.store.rolodex_lock import one_change_at_a_time
from atlas.store.rolodex_pages import (
    RULES,
    Refused,
    commit_all,
    edit_day,
    ensure_folder,
    first_rules,
    git,
    git_bytes,
    rebuild_index,
    text_in,
)
from atlas.store.rolodex_top_block import (
    FOLDERS,
    Kind,
    TopBlock,
    TopBlockProblem,
    is_handle,
    is_page_path,
    normal_handle,
    parse_top_block,
    split_page,
    top_fields,
)

_NOTE_LINK = re.compile(r"raw/[0-9]{4}/[0-9]{2}/[a-z0-9][a-z0-9._-]*\.md")
_NEEDED = frozenset(
    {"kind", "name", "stage", "who", "what", "source", "by", "account", "record", "owner"}
)
_PAGE_KINDS: tuple[str, ...] = get_args(Kind)
_FORGOT = "Forgot what the user asked"
_SINCE_FORGOTTEN = "A change since forgotten"
_WHOSE = re.compile(r"(?:By|Ask): \S+")


def forget(
    *,
    lines: Sequence[str],
    pages: Sequence[str],
    why: str,
    today: datetime.date,
    patterns: Sequence[re.Pattern[str]] = (),
) -> int:
    """Every line holding any of `lines` or found by one of `patterns`, and the files at `pages`
    with what names them, leave every file now and in every commit; how many Left out records were
    kept. Raises `Refused`, with nothing forgotten, when a kept page would fail its top block's
    check. Changes lose their ids, so an undo named before this one is refused."""
    folder = ensure_folder()
    with one_change_at_a_time():
        texts = [_said(text) for text in lines if text.strip()] + list(patterns)
        names: list[Words] = []
        dropped = set(pages)
        for path in pages:
            naming = _naming(folder, path)
            texts += naming.texts
            names += naming.names
            dropped |= _notes_cited(folder, path)
        what = _Forgotten(tuple(texts), tuple(names), records=_records(folder, dropped))
        what = _namesakes_kept(folder, dropped, what)
        kept = _left_out_kept(folder, pages, what)
        if pages:
            dropped |= _notes_holding(folder, what)
        gone_with = _left_without_what_they_need(folder, dropped, what)
        dropped |= gone_with
        what = replace(what, texts=(*what.texts, *(_links_to(path) for path in sorted(gone_with))))
        scrubbed = _files_without(folder, dropped, what)
        rolodex_held.drop_all()
        for path in sorted(dropped):
            (folder / path).unlink(missing_ok=True)
        for file, text in scrubbed.items():
            _write_whole(folder, file, text)
        commit_all(folder, by="user", why=f"{_FORGOT}: {' '.join(why.split())}")
        _rewrite_history(folder, dropped, what)
        _keep_left_out(folder, kept, why="Kept Left out by address after a forget", today=today)
        _unlink_index(paths.rolodex_index())
    rebuild_index()
    return len(kept)


def forget_everything(today: datetime.date) -> int:
    """The Rolodex gone but for who is Left out, kept by their handles alone, written `today`;
    how many were kept."""
    with one_change_at_a_time():
        rolodex_held.drop_all()
        kept = [
            (top.handles, {**_left_out_of(top), "source": "kept through Forget everything"})
            for _, top in _pages(paths.rolodex_dir(), "people")
            if top.left_out is not None and top.handles
        ]
        delete_folder(paths.rolodex_dir())
        _unlink_index(paths.rolodex_index())
    if not kept:
        return 0
    folder = ensure_folder()
    with one_change_at_a_time():
        _keep_left_out(
            folder, kept, why="Kept Left out by address through Forget everything", today=today
        )
    rebuild_index()
    return len(kept)


def _unlink_index(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)


def exported_files() -> list[tuple[str, str]]:
    """The folder's files as they stand, by path, without its history."""
    folder = ensure_folder()
    with one_change_at_a_time():
        found = (file.relative_to(folder).as_posix() for file in sorted(folder.rglob("*.md")))
        return [
            (path, text_in(folder, path) or "") for path in found if ".git" not in path.split("/")
        ]


type Words = re.Pattern[str]


@dataclass(frozen=True)
class _Forgotten:
    texts: tuple[Words, ...]
    names: tuple[Words, ...] = ()
    namesakes: frozenset[str] = frozenset()
    keep: frozenset[str] = frozenset()
    records: frozenset[str] = frozenset()

    def at(self, path: str) -> "_Forgotten":
        if path in self.records:
            return _Forgotten(())
        if path in self.namesakes:
            return replace(self, names=())
        if path == RULES:
            return replace(self, keep=frozenset(first_rules().splitlines(keepends=True)))
        return self

    def holds(self, text: str) -> bool:
        if any(pattern.search(text) for pattern in self.texts):
            return True
        if not any(pattern.search(text) for pattern in self.names):
            return False
        return not any(_links_to(path).search(text) for path in self.namesakes)

    def patterns(self) -> tuple[Words, ...]:
        return (*self.texts, *self.names)


type Kept = tuple[Sequence[str], dict[str, Any]]


def _left_out_kept(folder: Path, pages: Sequence[str], what: _Forgotten) -> list[Kept]:
    kept: list[Kept] = []
    for path, top in _pages(folder, "people"):
        if top.left_out is None or path in what.records:
            continue
        handles = list(top.handles) if path in pages else [h for h in top.handles if what.holds(h)]
        if handles:
            kept.append((handles, _left_out_without(_left_out_of(top), what)))
    return kept


def _pages(folder: Path, kind_folder: str) -> list[tuple[str, TopBlock]]:
    found: list[tuple[str, TopBlock]] = []
    for file in sorted((folder / kind_folder).glob("*.md")):
        path = file.relative_to(folder).as_posix()
        try:
            top = parse_top_block(file.read_text(encoding="utf-8"), path)
        except TopBlockProblem:
            continue
        found.append((path, top))
    return found


def _left_out_of(top: TopBlock) -> dict[str, Any]:
    return dict(cast("dict[str, Any]", top.fields.get("left_out") or {}))


def _left_out_without(left_out: dict[str, Any], what: _Forgotten) -> dict[str, Any]:
    return {
        key: (
            "forgotten" if key != "by" and isinstance(value, str) and what.holds(value) else value
        )
        for key, value in left_out.items()
    }


def _left_without_what_they_need(folder: Path, dropped: set[str], what: _Forgotten) -> set[str]:
    groups = {
        path
        for path, top in _pages(folder, "groups")
        if path not in dropped and not _value_without(top.fields["members"], what.at(path))
    }
    deals = {
        path
        for path, top in _pages(folder, "deals")
        if path not in dropped
        and (
            f"{top.fields['company']}.md" in dropped
            or any(what.at(path).holds(str(top.fields[key])) for key in ("company", "deal"))
        )
    }
    return groups | deals


def _links_to(path: str) -> Words:
    return re.compile(rf"(?<![\w-]){re.escape(path.removesuffix('.md'))}(?:\.md)?(?![\w-])")


def _keep_left_out(folder: Path, kept: Sequence[Kept], *, why: str, today: datetime.date) -> None:
    if not kept:
        return
    for handles, left in kept:
        slug = re.sub(r"[^a-z0-9]+", "-", handles[0].lower()).strip("-") or "someone"
        path, n = folder / "people" / f"{slug}.md", 2
        while path.exists():
            path, n = folder / "people" / f"{slug}-{n}.md", n + 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(left_out_record(handles, left, today), encoding="utf-8", newline="\n")
    commit_all(folder, by="user", why=why)


@dataclass(frozen=True)
class _Naming:
    texts: tuple[Words, ...]
    names: tuple[Words, ...]


def _naming(folder: Path, path: str) -> _Naming:
    file = folder / path
    links = (_links_to(path),)
    if not file.is_file():
        return _Naming(links, ())
    try:
        top = parse_top_block(file.read_text(encoding="utf-8"), path)
    except TopBlockProblem:
        return _Naming(links, ())
    handles = identity(top) if top.kind == "company" else top.handles
    read_as = {h.casefold() for handle in handles for h in (handle, handle.split("@")[0])}
    names = [n for n in _names_of(top) if n.casefold() not in read_as]
    texts = [_domain(h) if top.kind == "company" else _said(h) for h in handles]
    return _Naming((*links, *texts), tuple(whole_words(name) for name in names))


def _names_of(top: TopBlock) -> list[str]:
    other = [str(n) for n in cast("list[object]", top.fields.get("other_names") or [])]
    return [n for n in (top.name, *other) if n.strip()]


def _said(text: str) -> Words:
    if not is_handle(text):
        return whole_words(text)
    handle = normal_handle(text)
    kind, _, phone = handle.rpartition(":") if handle.startswith("whatsapp:") else ("", "", handle)
    if not re.fullmatch(r"\+\d+", phone):
        return whole_words(text)
    digits = r"[\s().-]*".join(phone[1:])
    prefix = rf"{kind}:\s*" if kind else r"(?<![\w+])"
    return re.compile(rf"{prefix}\+?\(?{digits}(?!\d)", re.I)


def _records(folder: Path, dropped: set[str]) -> frozenset[str]:
    return frozenset(
        path
        for path, top in _pages(folder, "people")
        if path not in dropped
        and top.left_out is not None
        and only_left_out(top, (folder / path).read_text(encoding="utf-8"))
    )


def _domain(domain: str) -> Words:
    return re.compile(rf"(?<![\w.@-]){re.escape(domain)}(?![\w-]|\.\w)", re.I)


def _namesakes_kept(folder: Path, dropped: set[str], what: _Forgotten) -> _Forgotten:
    namesakes = {
        path
        for kind_folder in FOLDERS
        for path, top in _pages(folder, kind_folder)
        if path not in dropped
        and any(pattern.search(name) for pattern in what.names for name in _names_of(top))
    }
    return replace(what, namesakes=frozenset(namesakes))


def _notes_cited(folder: Path, path: str) -> set[str]:
    file = folder / path
    return set(_NOTE_LINK.findall(file.read_text(encoding="utf-8"))) if file.is_file() else set()


def _notes_holding(folder: Path, what: _Forgotten) -> set[str]:
    raw = folder / "raw"
    return {
        file.relative_to(folder).as_posix()
        for file in raw.rglob("*.md")
        if what.holds(file.read_text(encoding="utf-8"))
    }


def _files_without(folder: Path, dropped: set[str], what: _Forgotten) -> dict[Path, str]:
    scrubbed: dict[Path, str] = {}
    for file in sorted(folder.rglob("*.md")):
        path = file.relative_to(folder).as_posix()
        if path.startswith(".git/") or path in dropped:
            continue
        before = text_in(folder, path) or ""
        after = _scrubbed(before, what.at(path))
        if after == before:
            continue
        problem = _problem(after, path) if is_page_path(path) and not _problem(before, path) else ""
        if problem:
            raise Refused(
                f"Nothing was forgotten: without those words {path} would no longer be a page"
                f" Atlas can read ({problem}). Write {path} so no field it needs holds them, or"
                " forget that page too, then forget again."
            )
        scrubbed[file] = after
    return scrubbed


def _write_whole(folder: Path, file: Path, text: str) -> None:
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="\n",
        dir=folder.parent,
        prefix=".rolodex-forget-",
        delete=False,
    ) as whole:
        whole.write(text)
    Path(whole.name).replace(file)


def _problem(text: str, path: str) -> str:
    try:
        parse_top_block(text, path)
    except TopBlockProblem as problem:
        return str(problem)
    return ""


def _scrubbed(text: str, what: _Forgotten) -> str:
    if not what.patterns():
        return text
    raw, body = split_page(text)
    if raw is not None:
        top = _top_without(raw, what)
        if top is not None:
            rest = _lines_without(body, what)
            return text if (top, rest) == (raw, body) else f"---\n{top}---\n{rest}"
    return _lines_without(text, what)


def _lines_without(text: str, what: _Forgotten) -> str:
    lines = text.splitlines(keepends=True)
    ends = list(accumulate(len(line) for line in lines))
    gone = {i for i, line in enumerate(lines) if what.holds(line)}
    for pattern in what.patterns():
        for found in pattern.finditer(text):
            first, last = bisect_right(ends, found.start()), bisect_right(ends, found.end() - 1)
            if last > first and what.holds("".join(lines[first : last + 1])):
                gone.update(range(first, last + 1))
    return "".join(line for i, line in enumerate(lines) if i not in gone or line in what.keep)


def _top_without(raw: str, what: _Forgotten) -> str | None:
    try:
        fields: object = top_fields(raw)
    except yaml.YAMLError:
        return None
    if not isinstance(fields, dict):
        return None
    kept: dict[str, Any] = {}
    for key, value in cast("dict[str, Any]", fields).items():
        if not _holds_within(value, what):
            kept[key] = value
            continue
        if key == "left_out" and isinstance(value, dict):
            kept[key] = _left_out_without(cast("dict[str, Any]", value), what)
            continue
        if key == "kind" and value in _PAGE_KINDS:
            kept[key] = value
            continue
        if key == "overview":
            continue
        cleaned = _value_without(value, what)
        if cleaned is not None:
            kept[key] = cleaned
        elif key in _NEEDED:
            kept[key] = "forgotten"
    if kept == fields:
        return raw
    return yaml.safe_dump(kept, sort_keys=False, allow_unicode=True)


def _value_without(value: object, what: _Forgotten) -> object:
    if isinstance(value, str):
        return None if what.holds(value) else value
    if isinstance(value, list):
        items: list[object] = []
        for item in cast("list[object]", value):
            if not _holds_within(item, what):
                items.append(item)
            elif (cleaned := _value_without(item, what)) is not None:
                items.append(cleaned)
        return items
    if isinstance(value, dict):
        kept: dict[str, object] = {}
        for key, item in cast("dict[str, object]", value).items():
            if not _holds_within(item, what):
                kept[key] = item
                continue
            cleaned = _value_without(item, what)
            if cleaned is None and key in _NEEDED:
                return None
            if cleaned is not None:
                kept[key] = cleaned
        return kept
    return value


def _holds_within(value: object, what: _Forgotten) -> bool:
    if isinstance(value, str):
        return what.holds(value)
    if isinstance(value, list):
        return any(_holds_within(item, what) for item in cast("list[object]", value))
    if isinstance(value, dict):
        return any(
            _holds_within(key, what) or _holds_within(item, what)
            for key, item in cast("dict[object, object]", value).items()
        )
    return False


def _rewrite_history(folder: Path, dropped: set[str], what: _Forgotten) -> None:
    exported = git_bytes(folder, "fast-export", "--all", "--signed-tags=strip", "--reencode=yes")
    stream = _filtered(exported, dropped, what)
    scratch_dir = Path(tempfile.mkdtemp(dir=folder.parent))
    try:
        fresh = scratch_dir / "repo"
        fresh.mkdir()
        git(fresh, "init", "-q", "-b", "main")
        git_bytes(fresh, "fast-import", "--quiet", "--force", given=stream)
        _swap(fresh / ".git", folder / ".git")
    finally:
        from atlas.folder_delete import delete_folder

        delete_folder(scratch_dir)
    # The index first, so the hard reset rewrites only a file that differs from the new head.
    git(folder, "reset", "-q", "main")
    git(folder, "reset", "-q", "--hard", "main")
    git(folder, "clean", "-q", "-fd")


_SWAP_FALLBACK_ERRNOS = frozenset(
    code
    for name in ("EINVAL", "ENOSYS", "ENOTSUP", "EOPNOTSUPP", "EXDEV")
    if (code := getattr(errno, name, None)) is not None
)


def _swap_via_aside(one: Path, other: Path) -> None:
    aside = one.with_name(one.name + "-old")
    os.replace(other, aside)
    try:
        os.replace(one, other)
    except OSError:
        os.replace(aside, other)
        raise
    os.replace(aside, one)


def _swap(one: Path, other: Path) -> None:
    """Atomically exchange `one` and `other` when supported, else move aside with rollback."""
    if sys.platform == "win32":
        _swap_via_aside(one, other)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    a, b = os.fsencode(one), os.fsencode(other)
    try:
        if sys.platform == "linux":
            failed = libc.renameat2(_AT_FDCWD, a, _AT_FDCWD, b, _RENAME_EXCHANGE)
        else:
            failed = libc.renamex_np(a, b, _RENAME_SWAP)
    except AttributeError:
        _swap_via_aside(one, other)
        return
    if failed:
        code = ctypes.get_errno()
        if code in _SWAP_FALLBACK_ERRNOS:
            _swap_via_aside(one, other)
            return
        raise OSError(code, os.strerror(code), str(one), None, str(other))


_AT_FDCWD = -100
_RENAME_EXCHANGE = 2  # linux/fs.h
_RENAME_SWAP = 2  # stdio.h on macOS


def _filtered(stream: bytes, dropped: set[str], what: _Forgotten) -> bytes:
    kept_marks = _marks_in_use(stream, dropped)
    out = bytearray()
    i = 0
    while i < len(stream):
        line, i = _line(stream, i)
        if line == b"blob":
            mark, i = _line(stream, i)
            header, i = _line(stream, i)
            data, i = _data(stream, header, i)
            at = kept_marks.get(mark.removeprefix(b"mark "))
            if at:
                blob = _scrubbed_bytes(data, what.at(min(at)))
                out += b"blob\n" + mark + b"\n" + _data_command(blob)
            continue
        if line.startswith(b"data "):
            data, i = _data(stream, line, i)
            out += _data_command(_message_without(data, what))
            continue
        if _changes_path(line) in dropped:
            continue
        out += line + b"\n"
    return bytes(out)


def _marks_in_use(stream: bytes, dropped: set[str]) -> dict[bytes, set[str]]:
    used: dict[bytes, set[str]] = {}
    i = 0
    while i < len(stream):
        line, i = _line(stream, i)
        if line.startswith(b"data "):
            _, i = _data(stream, line, i)
        elif line.startswith(b"M ") and (path := _changes_path(line)) not in dropped:
            used.setdefault(line.split(b" ", 3)[2], set()).add(path or "")
    return used


def _line(stream: bytes, i: int) -> tuple[bytes, int]:
    end = stream.index(b"\n", i)
    return stream[i:end], end + 1


def _data(stream: bytes, header: bytes, i: int) -> tuple[bytes, int]:
    size = int(header.removeprefix(b"data "))
    data = stream[i : i + size]
    i += size
    if stream[i : i + 1] == b"\n":
        i += 1
    return data, i


def _data_command(data: bytes) -> bytes:
    return b"data %d\n" % len(data) + data + b"\n"


def _changes_path(line: bytes) -> str | None:
    if line.startswith(b"M "):
        return line.split(b" ", 3)[3].decode("utf-8").strip('"')
    if line.startswith(b"D "):
        return line[2:].decode("utf-8").strip('"')
    return None


def _scrubbed_bytes(data: bytes, what: _Forgotten) -> bytes:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    return _scrubbed(text, what).encode("utf-8")


def _message_without(data: bytes, what: _Forgotten) -> bytes:
    try:
        why, *rest = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return data
    if what.holds(why):
        why = _FORGOT if why.startswith(_FORGOT) else _SINCE_FORGOTTEN
    # Git's trailers are the message's last paragraph.
    trailers = max((i for i, line in enumerate(rest) if not line.strip()), default=len(rest))
    kept = [
        line
        for i, line in enumerate(rest)
        if (i > trailers and _WHOSE.fullmatch(line)) or not what.holds(line)
    ]
    return "\n".join([why, *kept]).encode("utf-8")


def _forget_the_rolodex(forgetting: Forgetting) -> None:
    database = forgetting.database
    _carry_over_who_is_left_out(database, forgetting.today, forgetting.now)
    forgetting.kept_left_out = forget_everything(edit_day(forgetting.now))
    rolodex_forgotten.forget_all(database)
    rolodex_envelopes.forget_all(database)
    rolodex_to_read.forget_all(database)
    rolodex_readings.forget_all(database)
    rolodex_notes.forget_all(database)
    rolodex_uploads.forget_all()
    forget_old_tables(database)


def _carry_over_who_is_left_out(
    database: sqlite3.Connection, today: datetime.date, now: float
) -> None:
    with suppress(Refused):
        carry_over(database, today=today, now=now)


FORGETTING = (Step("Rolodex", Phase.AFTER_THE_SESSIONS, _forget_the_rolodex),)
