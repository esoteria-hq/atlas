"""Forgetting in the Rolodex, and taking it away: what the user forgets leaves the pages and every
commit (History is rewritten, so no copy stays), Forget everything deletes the folder with all
the Rolodex keeps in the database (`FORGETTING`), and Export holds its files
(.scratch/rolodex-wiki/spec.md, Forget and Export). Whoever is Left out stays Left out by their
handles alone through either forget (docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md).
A forget leaves every page it keeps a page, and every change in History whose it was, and takes
nothing of someone else of the same name nor of Atlas's own rules
(docs/adr/2026-11-16-a-forget-takes-what-names-them-and-nothing-of-anyone-else.md)."""

import ctypes
import os
import re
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
# A top block's fields a value can't be taken out of: the mapping holding one that is forgotten
# goes whole (a deal, a promise), and at the top they are kept, emptied of the words.
_NEEDED = frozenset(
    {"kind", "name", "stage", "who", "what", "source", "by", "account", "record", "owner"}
)
_PAGE_KINDS: tuple[str, ...] = get_args(Kind)
_FORGOT = "Forgot what the user asked"
_SINCE_FORGOTTEN = "A change since forgotten"
# The lines of a commit's message History reads who made it and its ask from (`rolodex_pages`
# writes them, `By: user` and `Ask: <task>`): code's words, kept whatever is forgotten.
_WHOSE = re.compile(r"(?:By|Ask): \S+")


def forget(
    *,
    lines: Sequence[str],
    pages: Sequence[str],
    why: str,
    patterns: Sequence[re.Pattern[str]] = (),
) -> int:
    """Every line holding any of `lines` (as whole words, case aside) or found by one of
    `patterns` (a forgotten topic's, `Topic.line_pattern`) leaves every file, and the
    files at `pages` go whole with what names them (their names, handles and paths, so every
    line about them goes too) and the source notes they cite or that name them, now and from
    every commit.

    Someone Left out whose page goes, or one of whose handles is forgotten, stays Left out by
    those handles alone (`rolodex_forgotten.left_out_record`, written after the rewrite), since
    honouring an opt-out matters more than forgetting; how many such records were kept.

    Every page kept still passes its top block's check: an `overview` holding the words goes
    whole (code writes a fresh one), a group left with no member and a deal page whose company or
    entry goes go as a page in `pages` does, with every line linking to them, and a forget that
    would leave a page failing the check raises `Refused`, naming the page, with nothing
    forgotten.

    The folder's history is written again without them; changes keep their order, who made them
    and their ask, but not their ids, so an undo named before this one is refused. A change
    whose why held the words says "A change since forgotten". Every reading's held copy is
    dropped before anything is forgotten (`rolodex_held.drop_all`).
    """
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
        _keep_left_out(folder, kept, why="Kept Left out by address after a forget")
        # The index is made again from nothing, so no forgotten words stay in its file.
        paths.rolodex_index().unlink(missing_ok=True)
    rebuild_index()
    return len(kept)


def forget_everything() -> int:
    """The Rolodex gone: its folder, its history and its index, every reading's held copy, but
    for who is Left out, kept by their handles alone so Atlas never writes to them; how many were
    kept."""
    with one_change_at_a_time():
        rolodex_held.drop_all()
        kept = [
            (top.handles, {**_left_out_of(top), "source": "kept through Forget everything"})
            for _, top in _pages(paths.rolodex_dir(), "people")
            if top.left_out is not None and top.handles
        ]
        delete_folder(paths.rolodex_dir())
        paths.rolodex_index().unlink(missing_ok=True)
    if not kept:
        return 0
    folder = ensure_folder()
    with one_change_at_a_time():
        _keep_left_out(folder, kept, why="Kept Left out by address through Forget everything")
    rebuild_index()
    return len(kept)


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
    """What a forget takes out: whatever holds one of `texts`, and whatever holds one of `names`
    (the names of the pages it forgets) but in a kept page that goes by one of them or a line
    linking such a page (`namesakes`, their links), since that is someone else of the same name.
    Lines in `keep` (Atlas's own rules, in RULES.md) are never taken, nor anything of a page in
    `records`, which only keeps someone Left out by their address (`only_left_out`), what a
    forget keeps."""

    texts: tuple[Words, ...]
    names: tuple[Words, ...] = ()
    namesakes: frozenset[str] = frozenset()
    keep: frozenset[str] = frozenset()
    records: frozenset[str] = frozenset()

    def at(self, path: str) -> "_Forgotten":
        """What is forgotten in the file at `path`."""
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
    """The Left out records a forget keeps: each Left out page forgotten, by all its handles,
    and each Left out page one of whose handles is forgotten, by those handles; why and source
    without the forgotten words."""
    kept: list[Kept] = []
    for path, top in _pages(folder, "people"):
        if top.left_out is None or path in what.records:
            continue
        handles = list(top.handles) if path in pages else [h for h in top.handles if what.holds(h)]
        if handles:
            kept.append((handles, _left_out_without(_left_out_of(top), what)))
    return kept


def _pages(folder: Path, kind_folder: str) -> list[tuple[str, TopBlock]]:
    """Every page of `kind_folder` (people, companies, groups) that can be read: its path and
    top block."""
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
    """Who is Left out stays Left out, by whoever left them out: only the words of why and
    where go."""
    return {
        key: (
            "forgotten" if key != "by" and isinstance(value, str) and what.holds(value) else value
        )
        for key, value in left_out.items()
    }


def _left_without_what_they_need(folder: Path, dropped: set[str], what: _Forgotten) -> set[str]:
    """The group pages every member of which is forgotten, with no member each no group; and the
    deal pages whose company or entry is forgotten, each a page of a deal no company holds."""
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
    """What a link to the page at `path` holds, with or without its .md, from any folder."""
    return re.compile(rf"(?<![\w-]){re.escape(path.removesuffix('.md'))}(?:\.md)?(?![\w-])")


def _keep_left_out(folder: Path, kept: Sequence[Kept], *, why: str) -> None:
    """Write each kept Left out record at a free path named by its first handle, as one commit of
    the user's, part of their forget. Held under `one_change_at_a_time` by the caller."""
    if not kept:
        return
    for handles, left in kept:
        slug = re.sub(r"[^a-z0-9]+", "-", handles[0].lower()).strip("-") or "someone"
        path, n = folder / "people" / f"{slug}.md", 2
        while path.exists():
            path, n = folder / "people" / f"{slug}-{n}.md", n + 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(left_out_record(handles, left), encoding="utf-8", newline="\n")
    commit_all(folder, by="user", why=why)  # the user's forget keeps them, not Atlas's reading


@dataclass(frozen=True)
class _Naming:
    texts: tuple[Words, ...]
    names: tuple[Words, ...]


def _naming(folder: Path, path: str) -> _Naming:
    """What names the page at `path`: a link to it and, from its top block, its handles (a
    company's domains, and any address or link at one) and its names, but a name that is only
    how one of its handles reads ("sales" for sales@acme.io), which names no one."""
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
    """Where `text` is said: a handle however it is written, as the Rolodex compares handles (a
    phone "+1 (415) 555-0123" as "+1 415 555 0123" or "+14155550123"), other words as whole
    words."""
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
    """The kept pages that only keep someone Left out by their address (`only_left_out`)."""
    return frozenset(
        path
        for path, top in _pages(folder, "people")
        if path not in dropped
        and top.left_out is not None
        and only_left_out(top, (folder / path).read_text(encoding="utf-8"))
    )


def _domain(domain: str) -> Words:
    """A company's domain wherever it is, a link to a page on it among them, but in an address."""
    return re.compile(rf"(?<![\w.@-]){re.escape(domain)}(?![\w-]|\.\w)", re.I)


def _namesakes_kept(folder: Path, dropped: set[str], what: _Forgotten) -> _Forgotten:
    """`what`, knowing the kept pages that go by a forgotten page's name: someone else's."""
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
    """What each kept file the forget changes will hold. Raises Refused, before anything is
    written, when a page that passes its top block's check would no longer pass it."""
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
    """`text` at `file` whole or not at all, so a reader that takes no lock never finds the page
    cut off; written beside `folder` first, so a stop leaves nothing in it."""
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
    """`text` without what is forgotten: a page's top block with those values taken out (so it
    stays a top block, written as it was when none is), and every other line holding one gone."""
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
    """`text` without each line holding what is forgotten, and without the lines a name spans
    when it runs over a line break ("Tom" ending one, "Reed" starting the next)."""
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
    """`raw` without what is forgotten, as it was when nothing is; None when it is no mapping."""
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
            # Code's own summary of the page's words: a fresh one is written at the next read.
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
    """`value`, which holds what is forgotten, without it; None when nothing of it is left. What
    holds none of it stays as written, a null among them."""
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
    """Whether any text inside `value`, a mapping's keys among them, holds what is forgotten."""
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
    """The folder's repo made again from a filtered copy of its history, so no object of the old
    one stays; its files are then the rewritten head's."""
    exported = git_bytes(folder, "fast-export", "--all", "--signed-tags=strip", "--reencode=yes")
    stream = _filtered(exported, dropped, what)
    with tempfile.TemporaryDirectory(dir=folder.parent) as scratch:
        fresh = Path(scratch) / "repo"
        fresh.mkdir()
        git(fresh, "init", "-q", "-b", "main")
        git_bytes(fresh, "fast-import", "--quiet", "--force", given=stream)
        _swap(fresh / ".git", folder / ".git")
    # The index first, so the hard reset rewrites only a file that differs from the new head.
    git(folder, "reset", "-q", "main")
    git(folder, "reset", "-q", "--hard", "main")
    git(folder, "clean", "-q", "-fd")


def _swap(one: Path, other: Path) -> None:
    """`one` and `other` exchanged in one step, so a reader that takes no lock finds the old repo
    or the new one and never no `.git` (issue 05: two renames left a moment with none): Linux's
    renameat2 on the engine's server, macOS's renamex_np where the developer runs it. Windows has
    no such exchange, so there the old repo is moved aside first and that moment comes back."""
    if sys.platform == "win32":
        aside = one.with_name(one.name + "-old")
        os.replace(other, aside)
        try:
            os.replace(one, other)
        except OSError:
            os.replace(aside, other)
            raise
        os.replace(aside, one)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    a, b = os.fsencode(one), os.fsencode(other)
    if sys.platform == "linux":
        failed = libc.renameat2(_AT_FDCWD, a, _AT_FDCWD, b, _RENAME_EXCHANGE)
    else:
        failed = libc.renamex_np(a, b, _RENAME_SWAP)
    if failed:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(one), None, str(other))


_AT_FDCWD = -100
_RENAME_EXCHANGE = 2  # linux/fs.h
_RENAME_SWAP = 2  # stdio.h on macOS


def _filtered(stream: bytes, dropped: set[str], what: _Forgotten) -> bytes:
    """A fast-export stream with dropped paths gone (their blobs unwritten, their changes and
    deletions both), and every blob (as forgotten at the paths it is at) and commit message
    without what is forgotten, each commit still whose it was (`_message_without`)."""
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
    """Each blob a kept path holds in some commit, and the paths it is at."""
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
    """The path a fast-export file change (M or D) names; None for any other line."""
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
    """A commit's message without what is forgotten, read as History reads it: a why (its first
    line) that held them says only that the change was since forgotten, the trailers saying who
    made the change and its ask stay, and every other line holding them goes, the user's word
    and a line of a why that only reads like a trailer among them."""
    try:
        why, *rest = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return data
    if what.holds(why):
        why = _FORGOT if why.startswith(_FORGOT) else _SINCE_FORGOTTEN
    # Who made it and its ask are the message's last paragraph (git's trailers), never its why.
    trailers = max((i for i, line in enumerate(rest) if not line.strip()), default=len(rest))
    kept = [
        line
        for i, line in enumerate(rest)
        if (i > trailers and _WHOSE.fullmatch(line)) or not what.holds(line)
    ]
    return "\n".join([why, *kept]).encode("utf-8")


def _forget_the_rolodex(forgetting: Forgetting) -> None:
    """The Rolodex's folder and index, what the user said to forget (the "don't relearn" markers
    among it), its envelopes, list of people to read, readings, notes, files handed in and the
    old Rolodex's tables, but for who is Left out, kept by address alone so Atlas never writes to
    them. Who the old tables leave out is carried onto a page first, if it never was."""
    database = forgetting.database
    with suppress(Refused):  # every page is written before the log that marks them
        carry_over(database, today=forgetting.today)
    forgetting.kept_left_out = forget_everything()
    rolodex_forgotten.forget_all(database)
    rolodex_envelopes.forget_all(database)
    rolodex_to_read.forget_all(database)
    rolodex_readings.forget_all(database)
    rolodex_notes.forget_all(database)
    rolodex_uploads.forget_all()
    forget_old_tables(database)


FORGETTING = (Step("Rolodex", Phase.AFTER_THE_SESSIONS, _forget_the_rolodex),)
