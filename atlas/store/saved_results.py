"""Saved results: the whole text of a long tool result, request or report, kept in its session's
own folder under `paths.saved_dir()` so Atlas can read or search any part of it later in that
session.

A saved result is wrapped at `LINE_CHARS` a line, at a space where there is one, so every
character sits on a line that can be read. Only a session's own folder is ever read, by a name
this module made; a saved result lives as long as its session and goes with it. A search by
pattern stops after `PATTERN_SECONDS`, so no pattern can hold the engine.
"""

import hashlib
import os
import re
import shutil
import time
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import regex

from atlas import paths
from atlas.source_refs import (
    SourceRef,
    current_sources,
    inherit_sources,
    read_sources,
    sources_json,
)
from atlas.text_security import redact

LINE_CHARS = 2_000
# A result longer than this keeps its start, with a last line saying how much more there was.
STORED_CHARS = 4_000_000
# How long one search may take, over every saved result it looks in.
PATTERN_SECONDS = 2.0
# More places than this in one search are not counted.
MOST_HITS = 1_000
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")


class NotSaved(Exception):
    """Nothing of that name is saved in the session; the message says so in words for the model."""


class BadPattern(Exception):
    """A pattern that isn't one, or took too long; the message says so in words for the model."""


@dataclass(frozen=True)
class Saved:
    name: str
    lines: tuple[str, ...]

    @property
    def chars(self) -> int:
        return sum(len(line) for line in self.lines) + len(self.lines) - 1


@dataclass(frozen=True)
class Hit:
    """One place a search found: its saved result and its first and last line (from 1)."""

    name: str
    first: int
    last: int


def save(
    session_id: str,
    title: str,
    text: str,
    *,
    now: float,
) -> Saved:
    """Save `text` as a session's result named after `title`: the same title and text name the
    same file, so an earlier result's name and lines never change under it. Raises OSError when
    the disk refuses."""
    text, title = redact(text), redact(title)
    if len(text) > STORED_CHARS:
        left = len(text) - STORED_CHARS
        text = (
            f"{text[:STORED_CHARS]}\n[Atlas kept the first {STORED_CHARS:,} characters;"
            f" {left:,} more weren't kept.]"
        )
    references = current_sources()
    provenance = sources_json(references) if references else ""
    # Distinct sources cannot silently reuse each other's immutable retained identity.
    identity = text + ("\0" + provenance if provenance else "")
    saved = Saved(_name(title, identity), tuple(wrapped(text)))
    folder = _folder(session_id)
    if (folder / f"{saved.name}.txt").is_file():
        # The same title and text: already saved, word for word.
        return saved
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if provenance:
        metadata = folder / f".{saved.name}.source.tmp"
        metadata.write_text(provenance, encoding="utf-8")
        os.replace(metadata, folder / f"{saved.name}.source.json")
    staged = folder / f".{saved.name}.tmp"
    staged.write_text("\n".join(saved.lines), encoding="utf-8")
    os.replace(staged, folder / f"{saved.name}.txt")
    os.utime(folder, (now, now))
    return saved


def names(session_id: str) -> list[str]:
    """The session's saved results, by name."""
    folder = _folder(session_id)
    if not folder.is_dir():
        return []
    return sorted(file.stem for file in folder.glob("*.txt") if _NAME.fullmatch(file.stem))


def lines(session_id: str, name: str) -> tuple[str, ...]:
    """The saved result's lines. Raises NotSaved for a name the session has nothing saved as."""
    if not _NAME.fullmatch(name) or name not in names(session_id):
        raise NotSaved(_not_saved(session_id, name))
    text = (_folder(session_id) / f"{name}.txt").read_text(encoding="utf-8")
    source = _folder(session_id) / f"{name}.source.json"
    try:
        references = read_sources(source.read_text(encoding="utf-8"))
    except OSError:
        references = (SourceRef(kind="unknown"),)
    inherit_sources(references)
    return tuple(text.split("\n"))


def search(
    session_id: str,
    pattern: str,
    within: list[str] | None = None,
    *,
    seconds: float = PATTERN_SECONDS,
) -> list[Hit]:
    """Every place the regular expression `pattern` (case ignored) matches in the session's saved
    results, or those named in `within`, in order; a match may run across lines. Raises NotSaved
    for a name the session has nothing saved as, and BadPattern for a pattern that isn't one or a
    search that took over `seconds`."""
    named = within if within is not None else names(session_id)
    return search_texts(((each, lines(session_id, each)) for each in named), pattern, seconds)


def search_texts(
    texts: Iterable[tuple[str, tuple[str, ...]]], pattern: str, seconds: float = PATTERN_SECONDS
) -> list[Hit]:
    """Every place `pattern` matches in `texts` (each a name and its lines), in order, at most
    MOST_HITS. Raises BadPattern for a pattern that isn't one or a search over `seconds`."""
    expression = _compiled(pattern)
    deadline = time.monotonic() + seconds  # real clock: a search's time limit
    found: list[Hit] = []
    for name, text in texts:
        found.extend(_hits(name, text, expression, deadline))
        if len(found) >= MOST_HITS:
            return found[:MOST_HITS]
    return found


def forget(session_id: str) -> None:
    """Delete the session's saved results."""
    shutil.rmtree(_folder(session_id), ignore_errors=True)


def _folder(session_id: str) -> Path:
    # A digest, so no session id can name a folder outside saved/.
    return paths.saved_dir() / hashlib.sha256(session_id.encode()).hexdigest()[:32]


def _name(title: str, text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].rstrip("-") or "result"
    digest = hashlib.sha256(f"{title}\0{text}".encode()).hexdigest()[:8]
    return f"{slug}-{digest}"


def wrapped(text: str) -> list[str]:
    """`text`'s lines, a last line break ending the last line, each line longer than LINE_CHARS
    wrapped at a space where there is one."""
    wrapped: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n").split("\n"):
        while len(line) > LINE_CHARS:
            space = line.rfind(" ", LINE_CHARS // 2, LINE_CHARS)
            cut = space + 1 if space > 0 else LINE_CHARS
            wrapped.append(line[:cut])
            line = line[cut:]
        wrapped.append(line)
    return wrapped


def _compiled(pattern: str) -> regex.Pattern[str]:
    try:
        return regex.compile(pattern, regex.IGNORECASE | regex.MULTILINE)
    except regex.error as error:
        raise BadPattern(f"That pattern isn't a valid regular expression: {error}.") from None


def _hits(
    name: str, saved: tuple[str, ...], pattern: regex.Pattern[str], deadline: float
) -> list[Hit]:
    starts: list[int] = []
    at = 0
    for line in saved:
        starts.append(at)
        at += len(line) + 1
    hits: list[Hit] = []
    try:
        for match in pattern.finditer(
            "\n".join(saved),
            timeout=max(0.01, deadline - time.monotonic()),  # real clock: a search's time limit
        ):
            first = bisect_right(starts, match.start())
            last = bisect_right(starts, max(match.start(), match.end() - 1))
            if hits and hits[-1].last >= first:
                hits[-1] = Hit(name, hits[-1].first, max(hits[-1].last, last))
            else:
                hits.append(Hit(name, first, last))
            if len(hits) >= MOST_HITS:
                break
    except TimeoutError:
        raise BadPattern(
            "The search took too long and was stopped: make the pattern simpler or more exact."
        ) from None
    return hits


def _not_saved(session_id: str, name: str) -> str:
    saved = names(session_id)
    if not saved:
        return "Nothing is saved in this session yet."
    return f"Nothing in this session is saved as {name!r}. Saved: {', '.join(saved)}."
