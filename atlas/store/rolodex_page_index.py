"""The Rolodex's throwaway index: its pages' top blocks, handles, links and words in SQLite,
rebuilt from the files alone and written by nothing else, so deleting it loses nothing
(.scratch/rolodex-wiki/spec.md, Guardrails code keeps, 5)."""

import datetime
import json
import re
import sqlite3
import unicodedata
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from atlas.store.rolodex_top_block import (
    PAGE_LINK,
    TopBlockProblem,
    is_page_path,
    parse_top_block,
    split_page,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pages (
    path TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    top TEXT NOT NULL,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS handles (handle TEXT NOT NULL, path TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS handles_by_handle ON handles (handle);
CREATE TABLE IF NOT EXISTS links (
    from_path TEXT NOT NULL,
    to_path TEXT NOT NULL,
    PRIMARY KEY (from_path, to_path)
);
CREATE INDEX IF NOT EXISTS links_by_to ON links (to_path);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
    path UNINDEXED, name, other_names, facts, body,
    tokenize = 'porter unicode61 remove_diacritics 2'
);
"""
_LINK = re.compile(rf"\[\[({PAGE_LINK})(?:\|[^\]]*)?\]\]")
_WORD = re.compile(r"\w+", re.UNICODE)
# Chinese and Japanese characters, which a name runs together with no space between words: each is
# a word of its own to search, so 雷 finds 李雷.
_UNSPACED = re.compile(r"([\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff])")
# Marks where a search's words matched a page's body, so a match on the name alone says nothing.
_MATCHED = "\x02"
# A phone's digits searched from any point a number is typed from: without its country code, or
# its local number alone.
_SHORTEST_PHONE = 7


@dataclass(frozen=True)
class IndexedPage:
    """One page as the index holds it: its path, kind, name and top block's fields."""

    path: str
    kind: str
    name: str
    top: dict[str, Any]
    updated: str


# Bumped whenever _SCHEMA, what is searched, `normal_handle` or how a page's handles are read
# (a phone in brackets) changes: an index of another shape is dropped and rebuilt. 6 stems words.
_SHAPE = "6"


def open_index(file: Path) -> sqlite3.Connection:
    """The index at `file`; one of another shape, or a file that is no sound database (cut short,
    overwritten), is thrown away first and starts empty, to be rebuilt from the files."""
    connection = sqlite3.connect(file, check_same_thread=False)
    if not _shaped(connection):
        connection.close()
        file.unlink(missing_ok=True)
        connection = sqlite3.connect(file, check_same_thread=False)
    connection.executescript(_SCHEMA)
    connection.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('shape', ?)", (_SHAPE,))
    connection.commit()
    return connection


def _shaped(connection: sqlite3.Connection) -> bool:
    try:
        row = connection.execute("SELECT value FROM meta WHERE key = 'shape'").fetchone()
    except sqlite3.OperationalError:
        return True
    except sqlite3.DatabaseError:
        return False
    return row is not None and row[0] == _SHAPE


def indexed_head(index: sqlite3.Connection) -> str | None:
    row = index.execute("SELECT value FROM meta WHERE key = 'head'").fetchone()
    return str(row[0]) if row else None


def rebuild(index: sqlite3.Connection, folder: Path, head: str | None) -> None:
    """Every page read again from `folder`, as of commit `head`."""
    with index:
        for table in ("pages", "handles", "links", "search"):
            index.execute(f"DELETE FROM {table}")
        for file in sorted(folder.glob("*/*.md")):
            _put(index, folder, file.relative_to(folder).as_posix())
        _set_head(index, head)


def refresh(
    index: sqlite3.Connection, folder: Path, paths: Iterable[str], head: str | None
) -> None:
    """The pages at `paths` read again (gone ones dropped), now as of commit `head`."""
    with index:
        for path in paths:
            if is_page_path(path):
                _drop(index, path)
                _put(index, folder, path)
        _set_head(index, head)


def page_for_handle(index: sqlite3.Connection, handle: str) -> list[str]:
    rows = index.execute("SELECT path FROM handles WHERE handle = ? ORDER BY path", (handle,))
    return [str(row[0]) for row in rows]


def person_names(index: sqlite3.Connection, handles: Collection[str]) -> dict[str, str]:
    """The name on the person page holding each of `handles` (each as `normal_handle` gives it),
    by the handle; of two pages holding one, the last by name."""
    rows = index.execute(
        "SELECT h.handle, p.name FROM handles h JOIN pages p ON p.path = h.path"
        " WHERE p.kind = 'person' AND h.handle IN (SELECT value FROM json_each(?))"
        " ORDER BY p.name COLLATE NOCASE, p.path",
        (json.dumps(list(handles)),),
    )
    return {str(handle): str(name) for handle, name in rows}


def indexed_page(index: sqlite3.Connection, path: str) -> IndexedPage | None:
    row = index.execute(
        "SELECT path, kind, name, top, updated FROM pages WHERE path = ?", (path,)
    ).fetchone()
    return _page(row) if row else None


def pages_at(index: sqlite3.Connection, paths: Collection[str]) -> dict[str, IndexedPage]:
    """The pages at `paths` that are indexed, by path."""
    rows = index.execute(
        "SELECT path, kind, name, top, updated FROM pages"
        " WHERE path IN (SELECT value FROM json_each(?))",
        (json.dumps(list(paths)),),
    )
    return {str(row[0]): _page(row) for row in rows}


def indexed_pages(index: sqlite3.Connection, kind: str | None = None) -> list[IndexedPage]:
    rows = index.execute(
        "SELECT path, kind, name, top, updated FROM pages WHERE ? IS NULL OR kind = ?"
        " ORDER BY name COLLATE NOCASE, path",
        (kind, kind),
    )
    return [_page(row) for row in rows]


@dataclass(frozen=True)
class Hit:
    """A page a search found, with the words around what matched on it."""

    page: IndexedPage
    said: str


@dataclass(frozen=True)
class Found:
    """What a search found, best first, and whether each page holds every word or only some."""

    hits: list[Hit]
    every_word: bool


def search(index: sqlite3.Connection, words: str, limit: int) -> Found:
    """Pages holding every word as the start of a word, in any of its forms, in their names or
    text, best first; with none, the pages holding the most of them."""
    terms = [f'"{term}"*' for term in _WORD.findall(_searchable(words))]
    if not terms:
        return Found([], every_word=True)
    every = _matching(index, " ".join(terms), limit)
    if every or len(terms) == 1:
        return Found(every, every_word=True)
    return Found(_matching(index, " OR ".join(terms), limit), every_word=False)


def _matching(index: sqlite3.Connection, query: str, limit: int) -> list[Hit]:
    rows = index.execute(
        "SELECT p.path, p.kind, p.name, p.top, p.updated,"
        " snippet(search, 4, ?, '', '…', 16) FROM search s"
        " JOIN pages p ON p.path = s.path WHERE search MATCH ?"
        " ORDER BY bm25(search, 0, 10, 5, 3, 1) LIMIT ?",
        (_MATCHED, query, limit),
    )
    return [Hit(_page(row[:5]), _said(str(row[5]))) for row in rows]


def _said(snippet: str) -> str:
    """The body's words around a match, or nothing when the body didn't match (the name did)."""
    if _MATCHED not in snippet:
        return ""
    return " ".join(snippet.replace(_MATCHED, "").split())


def all_links(index: sqlite3.Connection) -> list[tuple[str, str]]:
    """Every link between pages, as (from, to)."""
    rows = index.execute("SELECT from_path, to_path FROM links ORDER BY from_path, to_path")
    return [(str(a), str(b)) for a, b in rows]


def links_from(index: sqlite3.Connection, path: str) -> list[str]:
    rows = index.execute("SELECT to_path FROM links WHERE from_path = ? ORDER BY to_path", (path,))
    return [str(row[0]) for row in rows]


def links_to(index: sqlite3.Connection, path: str) -> list[str]:
    rows = index.execute(
        "SELECT from_path FROM links WHERE to_path = ? ORDER BY from_path", (path,)
    )
    return [str(row[0]) for row in rows]


def _put(index: sqlite3.Connection, folder: Path, path: str) -> None:
    file = folder / path
    if not is_page_path(path) or not file.is_file():
        return
    try:
        text = file.read_text(encoding="utf-8")
        top = parse_top_block(text, path)
    except (UnicodeDecodeError, TopBlockProblem):
        return
    fields = json.loads(json.dumps(top.fields, default=_plain))
    index.execute(
        "INSERT INTO pages (path, kind, name, top, updated) VALUES (?, ?, ?, ?, ?)",
        (path, top.kind, top.name, json.dumps(fields), str(fields.get("updated", ""))),
    )
    index.executemany(
        "INSERT INTO handles (handle, path) VALUES (?, ?)", [(h, path) for h in top.handles]
    )
    _, body = split_page(text)
    index.executemany(
        "INSERT OR IGNORE INTO links (from_path, to_path) VALUES (?, ?)",
        [(path, target) for target in sorted(_linked(body, fields, path))],
    )
    index.execute(
        "INSERT INTO search (path, name, other_names, facts, body) VALUES (?, ?, ?, ?, ?)",
        (
            path,
            _searchable(top.name),
            _searchable(" ".join(fields.get("other_names") or ())),
            _searchable(f"{_facts(fields)} {_phones(top.handles)}"),
            _searchable(body),
        ),
    )


def _searchable(words: str) -> str:
    """Words as search reads them, on a page and in a search alike: one form of each character
    (an accent typed as its own mark is the accented letter), Chinese and Japanese characters
    each a word."""
    return _UNSPACED.sub(r" \1 ", unicodedata.normalize("NFKC", words))


def _phones(handles: Iterable[str]) -> str:
    """Each phone handle's digits from every point a number is typed from."""
    digits = [h[1:] for h in handles if h.startswith("+") and h[1:].isdigit()]
    return " ".join(d[at:] for d in digits for at in range(len(d) - _SHORTEST_PHONE + 1))


def _facts(value: object) -> str:
    """Every word the top block holds, for search: titles, companies, handles, deals."""
    if isinstance(value, dict):
        return " ".join(_facts(v) for v in cast("dict[str, object]", value).values())
    if isinstance(value, list):
        return " ".join(_facts(v) for v in cast("list[object]", value))
    return "" if value is None or isinstance(value, bool) else str(value)


def links_in(text: str, path: str) -> set[str]:
    """The pages the page at `path` links to when it reads `text`, by its `[[links]]` and its top
    block (its company, members, people, companies, and its deals' people and pages), as the index
    keeps them; none when its top block can't be read."""
    try:
        top = parse_top_block(text, path)
    except TopBlockProblem:
        return set()
    return _linked(split_page(text)[1], json.loads(json.dumps(top.fields, default=_plain)), path)


def _linked(body: str, fields: dict[str, Any], path: str) -> set[str]:
    targets = set(_LINK.findall(body)) | _top_links(fields)
    targets.discard(path.removesuffix(".md"))
    return {target + ".md" for target in targets}


def _top_links(fields: dict[str, Any]) -> set[str]:
    company = fields.get("company")
    targets: set[str] = {company} if isinstance(company, str) else set()
    for key in ("members", "people", "companies"):
        listed: list[object] = fields.get(key) or []
        targets.update(each for each in listed if isinstance(each, str))
    deals: list[dict[str, Any]] = fields.get("deals") or []
    for deal in deals:
        people: list[object] = deal.get("people") or []
        targets.update(p for p in people if isinstance(p, str))
        if isinstance(page := deal.get("page"), str):
            targets.add(page)
    return targets


def _drop(index: sqlite3.Connection, path: str) -> None:
    for table, column in (("pages", "path"), ("handles", "path"), ("links", "from_path")):
        index.execute(f"DELETE FROM {table} WHERE {column} = ?", (path,))
    index.execute("DELETE FROM search WHERE path = ?", (path,))


def _set_head(index: sqlite3.Connection, head: str | None) -> None:
    index.execute(
        "INSERT INTO meta (key, value) VALUES ('head', ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (head or "",),
    )


def _page(row: tuple[Any, ...]) -> IndexedPage:
    return IndexedPage(str(row[0]), str(row[1]), str(row[2]), json.loads(row[3]), str(row[4]))


def _plain(value: object) -> str:
    if isinstance(value, datetime.date):
        return value.isoformat()
    return str(value)
