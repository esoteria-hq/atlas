"""What the user said to forget from the Rolodex (`rolodex_forgotten`), each a mark of its kind:
a person (the names and handles their page had, or an address the user forgot alone), a company
(its page's names and domains), a group, a deal page or a topic page (its page's names, the topic
page's kept as `topic_page`, never `topic`, the marker's), or a line (its words). The list of
people to read (`rolodex_to_read`) leaves forgotten addresses out, and the folder's one writer
(`rolodex_pages.write`) writes no page that would bring one back (`brought_back`): a person or
company page holding one of its handles or domains, or going by one of its names however written
and no page kept through the forget; nor any file holding a forgotten line it didn't hold before
(`words_brought_back`) or newly naming a forgotten person (`people_named`). UpdateMemory keeps
them out of memory too (`named_in`, a person by a full name or handle). The user's own word
writes it anyway and lifts the mark (`lift`); naming them on another page lifts none. Left out
is the exception, so an opt-out always holds: a record that only keeps someone Left out by their
address (`only_left_out`) brings no one back, and no Left out is searched for a forgotten line
(`outside_left_out`) (docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md).

A topic mark is the "don't relearn" marker a line the user forgot on What Atlas knows keeps
instead of its words: the topic of each wording the line had (`atlas.forgotten_topics`), one
marker per Forget (`keep_marker`). Memory, the memory upkeep and the Rolodex's writer keep nothing
on any of them either, and the user sees the marker on What Atlas knows (`markers`) and can
remove it, all its topics at once (`lift`)
(docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md)."""

import datetime
import json
import re
import sqlite3
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, cast

import yaml

from atlas.forgotten_topics import Topic
from atlas.store import rolodex_page_index as page_index
from atlas.store.db import transaction
from atlas.store.rolodex_rules import folded
from atlas.store.rolodex_top_block import Kind as PageKind
from atlas.store.rolodex_top_block import (
    TopBlock,
    TopBlockProblem,
    is_page_path,
    normal_handle,
    parse_top_block,
    split_page,
)

# Every forgotten person's handle, for a query that leaves them out.
FORGOTTEN_HANDLES = (
    "SELECT h.value FROM rolodex_forgotten f, json_each(f.handles) h WHERE f.kind = 'person'"
)

type Kind = Literal["person", "company", "group", "deal", "topic_page", "words", "topic"]
# The mark each kind of page leaves: its own kind, but a topic page's, as `topic` is the "don't
# relearn" marker's.
_MARK_OF: dict[PageKind, Kind] = {
    "person": "person",
    "company": "company",
    "group": "group",
    "deal": "deal",
    "topic": "topic_page",
}


@dataclass(frozen=True)
class Forgotten:
    """One thing forgotten: a person's names as written and handles as the Rolodex compares them
    (`normal_handle`), a company's names and domains (as `handles`), a line's words (its one
    name), or a topic's label (its one name)."""

    names: tuple[str, ...]
    handles: tuple[str, ...]
    kind: Kind = "person"


def of_page(text: str, path: str) -> Forgotten | None:
    """What a page names what it is about by, as the mark its kind leaves; None for a page that
    can't be read."""
    try:
        top = parse_top_block(text, path)
    except TopBlockProblem:
        return None
    return Forgotten(_names(top), identity(top), _MARK_OF[top.kind])


def of_handle(handle: str) -> Forgotten:
    """An address, phone or other handle the user forgot on its own."""
    return Forgotten((), (normal_handle(handle),))


def of_words(line: str) -> Forgotten:
    """A line the user forgot that is no handle alone: its words, whole, case aside."""
    return Forgotten((line.strip(),), (), "words")


def of_topics(topics: Sequence[Topic]) -> Forgotten:
    """The "don't relearn" marker of a line forgotten on What Atlas knows: the label of each
    wording's topic, the forgotten wording's first."""
    return Forgotten(tuple(dict.fromkeys(topic.label for topic in topics)), (), "topic")


@dataclass(frozen=True)
class Marker:
    """A "don't relearn" marker as What Atlas knows lists it: its id, the labels of the topics
    one Forget keeps out (the forgotten wording's first, then every other wording's) and when it
    was kept (Unix seconds)."""

    id: int
    topics: tuple[str, ...]
    at: float


def markers(database: sqlite3.Connection) -> list[Marker]:
    """Every "don't relearn" marker, oldest first."""
    rows = database.execute(
        "SELECT id, names, forgotten_at FROM rolodex_forgotten WHERE kind = 'topic' ORDER BY id"
    )
    return [Marker(int(i), tuple(_strings(names)), float(at)) for i, names, at in rows]


def keep_marker(database: sqlite3.Connection, topics: Sequence[Topic], *, now: float) -> Marker:
    """The one marker of a Forget whose wordings have `topics`, the forgotten wording's first. A
    marker already holding that first topic (the same line forgotten again, from any of its
    wordings) is kept, gaining any topic it lacks, so forgetting again keeps the one marker."""
    wanted = of_topics(topics).names
    with transaction(database):
        kept = next((each for each in markers(database) if wanted[0] in each.topics), None)
        if kept is None:
            row = database.execute(
                "INSERT INTO rolodex_forgotten (kind, names, handles, forgotten_at)"
                " VALUES ('topic', ?, '[]', ?)",
                (json.dumps(wanted), now),
            )
            return Marker(int(row.lastrowid or 0), wanted, now)
        merged = tuple(dict.fromkeys((*kept.topics, *wanted)))
        if merged != kept.topics:
            database.execute(
                "UPDATE rolodex_forgotten SET names = ? WHERE id = ?", (json.dumps(merged), kept.id)
            )
        return Marker(kept.id, merged, kept.at)


def topics_in(database: sqlite3.Connection, text: str) -> list[str]:
    """The labels of the marked topics one of whose lines `text` holds, oldest first."""
    return [
        topic
        for each in markers(database)
        for topic in each.topics
        if Topic(topic).line_pattern().search(text)
    ]


def identity(top: TopBlock) -> tuple[str, ...]:
    """What tells a page's person or company apart from a namesake: a person's handles, a
    company's domains; a group has only its names."""
    if top.kind == "person":
        return top.handles
    return domains(top.fields)


def domains(fields: Mapping[str, object]) -> tuple[str, ...]:
    """A company's domains as the Rolodex compares them: trimmed, lowercased."""
    given = cast("list[object]", fields.get("domains") or [])
    return tuple(dict.fromkeys(str(d).strip().lower() for d in given if str(d).strip()))


def whole_words(words: str) -> re.Pattern[str]:
    """`words` as whole words, case and spacing aside: "Al" holds in "Al signed." but not in
    "deal", and "Tom Reed" in "Tom  Reed" and across a line break."""
    spaced = r"\s+".join(re.escape(word) for word in words.split())
    return re.compile(r"(?<![\w@./-])" + spaced + r"(?![\w@-]|[./]\w)", re.I)


def mark(database: sqlite3.Connection, people: Sequence[Forgotten], *, now: float) -> None:
    """Keep a mark of each of `people` but one already kept: forgetting again adds none."""
    with transaction(database):
        kept = set(database.execute("SELECT kind, names, handles FROM rolodex_forgotten"))
        rows = dict.fromkeys(
            (each.kind, json.dumps(each.names), json.dumps(each.handles)) for each in people
        )
        database.executemany(
            "INSERT INTO rolodex_forgotten (kind, names, handles, forgotten_at)"
            " VALUES (?, ?, ?, ?)",
            [(*row, now) for row in rows if row not in kept],
        )


def left_by(database: sqlite3.Connection, deleted: Sequence[Forgotten]) -> tuple[int, ...]:
    """The marks a delete on the user's word left for the pages it took, which named what
    `deleted` name (`mark` keeps each just so): those an undo of that delete lifts. No mark of
    just what a page names stands while the page does (the folder's writer refuses or lifts it),
    and a forget takes its page out of History, so such a mark is that delete's, never a
    forget's."""
    wanted = {(each.kind, json.dumps(each.names), json.dumps(each.handles)) for each in deleted}
    rows = database.execute("SELECT id, kind, names, handles FROM rolodex_forgotten ORDER BY id")
    return tuple(int(i) for i, kind, names, handles in rows if (kind, names, handles) in wanted)


@dataclass(frozen=True)
class BroughtBack:
    """The marks a page would bring back (`refused` without the user's word), and those the
    user's word on it lifts (`lifted`)."""

    refused: tuple[int, ...]
    lifted: tuple[int, ...]


def brought_back(
    database: sqlite3.Connection,
    top: TopBlock,
    kept: Collection[str],
    before: TopBlock | None = None,
) -> BroughtBack:
    """What a person or company page with top block `top` would bring back of its own kind,
    `kept` being those of its handles (a company's domains) some page already holds and `before`
    the page as the folder holds it, if it does. A page holding a marked handle brings that mark
    back; one going by a marked name (`goes_by`) brings it back unless it is a kept page: one
    sharing a handle with another page kept, not forgotten, or one that already went by that name
    at a handle it keeps, since the same person may be reached at a new handle. A page that takes
    the name only now, a record of an address alone grown into a page among them, is no kept page.
    The user's word lifts a mark matched by a handle, or by a name on a page with no handle: a
    namesake at a new handle the user asked for is someone else, and the forgotten one stays
    forgotten."""
    marked = [each for each in _marks(database) if each.kind == _MARK_OF[top.kind]]
    own = set(identity(top))
    forgotten = {handle for each in marked for handle in each.handles}
    held: set[str] = set(identity(before)) if before and before.kind == top.kind else set()
    elsewhere = bool((own & set(kept)) - held - forgotten)
    refused: list[int] = []
    lifted: list[int] = []
    for each in marked:
        if own & set(each.handles):
            refused.append(each.id)
            lifted.append(each.id)
        elif goes_by(_names(top), each.names):
            was = before is not None and goes_by(_names(before), each.names)
            if not (elsewhere or (was and (own & held) - forgotten)):
                refused.append(each.id)
            if not own:
                lifted.append(each.id)
    return BroughtBack(tuple(refused), tuple(lifted))


def goes_by(names: Collection[str], marked: Collection[str]) -> bool:
    """Whether a page going by `names` goes by one of the `marked` names, however it is written:
    a name of two words or more by all its words, in any order, among others ("Reed, Tom" and
    "Tom A. Reed" go by "Tom Reed"); a name of one word by that word alone."""
    words = [set(_WORD.findall(name.casefold())) for name in names]
    for name in marked:
        wanted = set(_WORD.findall(name.casefold()))
        if len(wanted) > 1 and any(wanted <= each for each in words):
            return True
        if any(wanted == each for each in words if wanted):
            return True
    return False


_WORD = re.compile(r"\w+")


def forgotten_words(database: sqlite3.Connection) -> list[tuple[int, re.Pattern[str]]]:
    """Each forgotten line's mark and its words, as `whole_words` finds them, and each marker and
    a line on any of its topics."""
    found: list[tuple[int, re.Pattern[str]]] = []
    for each in _marks(database):
        if each.kind == "words":
            found.append((each.id, whole_words(each.names[0])))
        elif each.kind == "topic":
            found += [(each.id, Topic(label).line_pattern()) for label in each.names]
    return found


def words_brought_back(
    database: sqlite3.Connection, path: str, text: str, before: str | None
) -> tuple[int, ...]:
    """The forgotten lines the file at `path` would hold as `text` and didn't as `before` (the
    file as it was, if any): the marks a write of it would bring back. What keeps someone Left
    out is not looked in (`outside_left_out`)."""
    now, was = outside_left_out(path, text), outside_left_out(path, before or "")
    return tuple(
        mark_id
        for mark_id, words in forgotten_words(database)
        if words.search(now) and not words.search(was)
    )


def people_named(
    database: sqlite3.Connection,
    index: sqlite3.Connection,
    path: str,
    text: str,
    before: str | None,
) -> tuple[int, ...]:
    """The forgotten people the file at `path` would name as `text` and didn't as `before`, read
    as memory reads them (`named_in`: a full name or a handle, never a first name alone), each but
    a name a page the Rolodex keeps goes by (`index`), or the page itself (a company named like
    them forgets no one, and `brought_back` judges a person page by its name). What keeps someone
    Left out is not looked in (`outside_left_out`)."""
    top = top_of(path, text)
    kept = [
        str(name)
        for page in page_index.indexed_pages(index)
        for name in (page.name, *cast("list[object]", page.top.get("other_names") or []))
    ]
    named = naming(database, [*kept, *(_names(top) if top else ())])
    people = {each.id for each in _marks(database) if each.kind == "person"}
    was = set(named(outside_left_out(path, before or "")))
    return tuple(m for m in named(outside_left_out(path, text)) if m in people and m not in was)


def outside_left_out(path: str, text: str) -> str:
    """The file at `path` as `text` without what keeps someone Left out, where a forgotten line
    is never looked for: a person page's `left_out` (by, source, why) and its "Left out:" lines,
    or all of a page that holds nothing else, however it is named. An opt-out may say anything
    and is never refused for it; it lifts nothing either."""
    top = top_of(path, text)
    if top is None or top.kind != "person" or top.left_out is None:
        return text
    if _left_out_only(top, text):
        return ""
    _, body = split_page(text)
    rest = [line for line in body.splitlines() if not line.strip().startswith("Left out:")]
    return "\n".join([*_scalars({k: v for k, v in top.fields.items() if k != "left_out"}), *rest])


def named_in(
    database: sqlite3.Connection, text: str, kept_names: Collection[str]
) -> tuple[int, ...]:
    """The marks `text`, kept somewhere other than the Rolodex (memory), would bring back: a
    forgotten line it holds, a forgotten handle or domain, a forgotten company's name, or a
    forgotten person's full name (`_identifying`), each but a name a kept page goes by
    (`kept_names`: Atlas can't tell which of two namesakes words mean, so a kept one may be
    named), or any of a marker's topics (`Topic.holds`)."""
    return naming(database, kept_names)(text)


def naming(
    database: sqlite3.Connection, kept_names: Collection[str]
) -> Callable[[str], tuple[int, ...]]:
    """`named_in` for many texts, the marks read once."""
    kept = {folded(name) for name in kept_names}
    said: list[tuple[int, list[re.Pattern[str]] | list[Topic]]] = []
    for each in _marks(database):
        if each.kind == "topic":
            said.append((each.id, [Topic(label) for label in each.names]))
            continue
        names = [n for n in _identifying(each) if each.kind == "words" or folded(n) not in kept]
        said.append((each.id, [whole_words(w) for w in (*names, *each.handles) if w.strip()]))

    def named(text: str) -> tuple[int, ...]:
        return tuple(
            mark_id
            for mark_id, found in said
            if any(f.holds(text) if isinstance(f, Topic) else f.search(text) for f in found)
        )

    return named


def _identifying(each: "_Mark") -> list[str]:
    """The names that tell a mark's person apart in words: their full names, never a first name or
    nickname alone ("Sam" is many people); a company's names and a line's words, all."""
    if each.kind != "person":
        return each.names
    return [name for name in each.names if len(name.split()) > 1]


def only_left_out(top: TopBlock, text: str) -> bool:
    """Whether a person page is only what keeps someone Left out, named by one of its handles
    (`_left_out_only`). A forgotten person who asks not to be written to (or whom the user leaves
    out) keeps this much, so every send still finds them Left out, and nothing more."""
    return _left_out_only(top, text) and normal_handle(top.name) in top.handles


def _left_out_only(top: TopBlock, text: str) -> bool:
    """Whether a person page holds nothing but its name, handles and Left out, its body only its
    heading and why."""
    if top.kind != "person" or top.left_out is None:
        return False
    if set(top.fields) - {"kind", "name", "handles", "left_out", "updated"}:
        return False
    _, body = split_page(text)
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    return all(line == f"# {top.name}" or line.startswith("Left out:") for line in lines)


def top_of(path: str, text: str | None) -> TopBlock | None:
    """The top block of the page at `path` as `text`; None for no page or one that can't be read."""
    if text is None or not is_page_path(path):
        return None
    try:
        return parse_top_block(text, path)
    except TopBlockProblem:
        return None


def _scalars(value: object) -> list[str]:
    """Every text, number and date in a top block's `value`, one to a line."""
    if isinstance(value, Mapping):
        return [s for v in cast("Mapping[object, object]", value).values() for s in _scalars(v)]
    if isinstance(value, list):
        return [s for v in cast("list[object]", value) for s in _scalars(v)]
    return [] if value is None else [str(value)]


def left_out_record(handles: Sequence[str], left_out: Mapping[str, object]) -> str:
    """The page that keeps someone Left out by `handles` alone (`only_left_out`): named by the
    first, holding them and `left_out` ({by, source, why}), its body its heading and why."""
    name = handles[0].strip()
    fields = {
        "kind": "person",
        "name": name,
        "handles": [handle.strip() for handle in handles],
        "left_out": dict(left_out),
        "updated": datetime.date.today(),  # noqa: TID251 - written before the clock rule
    }
    top = yaml.safe_dump(fields, sort_keys=False, allow_unicode=True)
    why = " ".join(str(left_out.get("why") or "").split())
    return f"---\n{top}---\n\n# {name}\n" + (f"\nLeft out: {why}\n" if why else "")


def is_forgotten(database: sqlite3.Connection, handle: str) -> bool:
    """Whether the user said to forget whoever `handle` reaches."""
    wanted = normal_handle(handle)
    return any(e.kind == "person" and wanted in e.handles for e in _marks(database))


def asked(
    database: sqlite3.Connection, marks: Sequence[int], users_word: str | None
) -> tuple[int, ...]:
    """Of `marks` a write would bring back, those the user's word asks back: none without a word,
    else those it names (`named_in`: the forgotten line, a handle, a name), so their word about
    one thing brings back nothing else they said to forget."""
    named = set(named_in(database, users_word, ())) if users_word else set[int]()
    return tuple(mark_id for mark_id in marks if mark_id in named)


def unasked(
    database: sqlite3.Connection, marks: Sequence[int], users_word: str | None
) -> tuple[int, ...]:
    """Of `marks`, those the user's word doesn't ask back (`asked`)."""
    taken = asked(database, marks, users_word)
    return tuple(mark_id for mark_id in marks if mark_id not in taken)


def name_of(database: sqlite3.Connection, marks: Sequence[int]) -> str:
    """How the first of `marks` names what was forgotten: a person's or company's name, else
    their handle; a line's words in quotes."""
    row = database.execute(
        "SELECT kind, names, handles FROM rolodex_forgotten WHERE id = ?", (marks[0],)
    ).fetchone()
    if row is None:
        return "them"
    if row[0] in ("words", "topic"):
        return f"“{next(iter(_strings(row[1])), '')}”"
    return next(iter(_strings(row[1]) + _strings(row[2])), "them")


def lift(database: sqlite3.Connection, marks: Sequence[int]) -> None:
    """The user brought these back."""
    with transaction(database):
        database.executemany("DELETE FROM rolodex_forgotten WHERE id = ?", [(m,) for m in marks])


def forget_all(database: sqlite3.Connection) -> None:
    """Forget everything: not even what the user said to forget is kept."""
    with transaction(database):
        database.execute("DELETE FROM rolodex_forgotten")


def _names(top: TopBlock) -> tuple[str, ...]:
    other = [str(n) for n in cast("list[object]", top.fields.get("other_names") or [])]
    return tuple(dict.fromkeys(n.strip() for n in (top.name, *other) if n.strip()))


@dataclass(frozen=True)
class _Mark:
    id: int
    kind: Kind
    names: list[str]
    handles: list[str]


def _marks(database: sqlite3.Connection) -> list[_Mark]:
    rows = database.execute("SELECT id, kind, names, handles FROM rolodex_forgotten ORDER BY id")
    return [
        _Mark(int(i), cast("Kind", kind), _strings(names), _strings(handles))
        for i, kind, names, handles in rows
    ]


def _strings(raw: str) -> list[str]:
    return [str(value) for value in cast("list[object]", json.loads(raw))]
