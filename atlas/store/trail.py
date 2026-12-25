"""The Trail's records kept in the store, each source read whole and worded for What Atlas did:
routine runs, briefs and published files.

Never reads the LLM wiki's log:
docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md."""

import json
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Literal, NamedTuple, cast

from atlas.store import published_files, round_wake_ups
from atlas.store.briefs import plain
from atlas.store.lifecycles import TASKS
from atlas.store.worth import Worth
from atlas.work_areas import WorkArea

type Kind = Literal["made", "did", "learned"]
type Undo = Literal["offered", "undone"]
type ByKind = Literal[
    "yes",
    "spoken",
    "typed",
    "asked",
    "routine",
    "own",
    "round",
    "tidy_up",
    "rule",
    "always_allow",
    "auto_review",
    "allowed_once",
]

PEOPLE_A_DAY = 3
_ANSWER_CHARS = 4_000
_LINE_CHARS = 120

_BRIEF_KINDS = {
    "morning": "Morning brief",
    "pre": "Before the meeting",
    "post": "After the meeting",
}
_FILE_KINDS: dict[str, str] = {
    "pdf": "PDF",
    "office": "Office file",
    "text": "Text file",
    "markdown": "Markdown",
    "image": "Image",
    "video": "Video",
    "doc": "Doc",
    "canvas": "Canvas",
    "other": "File",
}
_TITLED = frozenset({"doc", "canvas"})


@dataclass(frozen=True)
class Link:
    to: Literal[
        "document", "file", "session", "meeting", "memory", "routines", "person", "card", "settings"
    ]
    id: str | None = None
    tab: str | None = None


@dataclass(frozen=True)
class By:
    kind: ByKind
    name: str | None = None


@dataclass(frozen=True)
class Sent:
    to: tuple[str, ...]
    subject: str | None
    body: str


@dataclass(frozen=True)
class Run:
    status: Literal["success", "failed", "skipped"]
    count: int


@dataclass(frozen=True)
class Entry:
    """One Trail record as the store words it; `at` in Unix seconds."""

    id: str
    kind: Kind
    at: float
    text: str
    detail: str | None = None
    origin: str | None = None
    live: Literal["writing", "paused"] | None = None
    link: Link | None = None
    out: bool = False
    by: By | None = None
    worth: Worth | None = None
    answer: bool = False
    worth_shown: bool = True
    done: bool = False
    changed: tuple[str, ...] = ()
    sent: Sent | None = None
    run: Run | None = None
    went_without_card: bool = False
    yes: str | None = None
    covers: int = 1
    task_id: str | None = None
    # The session it was done or made in, where the store knows it: its work area is that chat's,
    # unless it has its own (`area`).
    session_id: str | None = None
    # Its own work area: a card's, as its rules gave it when it was made; None to read its
    # session's.
    area: WorkArea | None = None
    # The user's Undo of it: offered while it can be pressed, undone once it took; None for
    # anything with no Undo (a skill the review saved itself has one, `trail_cards`).
    undo: Undo | None = None


class Placed(NamedTuple):
    """A record known only by when it happened and what it is, for its source to word by its id."""

    at: float
    id: str
    kind: Kind
    live: None = None


RUN = "run:"


def line(text: str, most: int = _LINE_CHARS) -> str:
    """The first line of `text` that isn't a heading, as the words its Markdown shows, cut to
    `most` characters."""
    first = next(
        (
            words
            for each in text.splitlines()
            if each.strip() and not each.startswith("#") and (words := plain(each))
        ),
        "",
    )
    return first if len(first) <= most else first[: most - 1].rstrip() + "…"


def among(ids: Collection[str]) -> str:
    return json.dumps(sorted(ids))


def tasks_and_above(database: sqlite3.Connection, task_ids: Collection[str]) -> set[str]:
    """`task_ids` and every task above them."""
    rows = database.execute(
        "WITH RECURSIVE up(id) AS (SELECT value FROM json_each(?)"
        " UNION SELECT t.parent_id FROM up CROSS JOIN tasks t ON t.id = up.id"
        "  WHERE t.parent_id IS NOT NULL)"
        " SELECT id FROM up",
        (among(task_ids),),
    )
    return {str(task) for (task,) in rows}


# `only` below holds each task asked about and every task above it. The `+` keeps SQLite reading
# the tables in the order it does without `only`, since the last routine read for a task wins.
_ONLY = "IN (SELECT value FROM json_each(:only))"


def routine_tasks(
    database: sqlite3.Connection, only: Collection[str] | None = None
) -> dict[str, tuple[str, str]]:
    narrow = only is not None
    rows = database.execute(
        "WITH RECURSIVE tree(task_id, routine_id) AS ("
        " SELECT task_id, routine_id FROM routine_runs WHERE task_id IS NOT NULL"
        f"{f' AND +task_id {_ONLY}' if narrow else ''}"
        " UNION SELECT task_id, routine_id FROM execution_cards"
        f"{f' WHERE +task_id {_ONLY}' if narrow else ''}"
        " UNION SELECT t.id, tree.routine_id FROM tasks t JOIN tree ON t.parent_id = tree.task_id"
        f"{f' WHERE +t.id {_ONLY}' if narrow else ''})"
        " SELECT tree.task_id, r.id, r.name FROM tree JOIN routines r ON r.id = tree.routine_id",
        {"only": among(only)} if only is not None else {},
    )
    return {str(task): (str(routine), str(name)) for task, routine, name in rows}


def atlas_tasks(database: sqlite3.Connection, only: Collection[str] | None = None) -> set[str]:
    narrow = only is not None
    rows = database.execute(
        "WITH RECURSIVE tree(task_id) AS ("
        " SELECT task_id FROM execution_cards WHERE origin_kind IN ('event', 'connection', 'check',"
        f" 'follow'){f' AND +task_id {_ONLY}' if narrow else ''}"
        f" UNION SELECT id FROM tasks WHERE trigger = 'round'{f' AND id {_ONLY}' if narrow else ''}"
        " UNION SELECT t.id FROM tasks t JOIN tree ON t.parent_id = tree.task_id"
        f"{f' WHERE +t.id {_ONLY}' if narrow else ''})"
        " SELECT task_id FROM tree",
        {"only": among(only)} if only is not None else {},
    )
    return {str(task) for (task,) in rows}


def root_sessions(
    database: sqlite3.Connection, only: Collection[str] | None = None
) -> dict[str, str]:
    """Each task id mapped to the session id of its highest existing ancestor task."""
    rows = {
        str(task_id): (str(parent_id) if parent_id is not None else None, str(session_id))
        for task_id, parent_id, session_id in database.execute(
            "SELECT id, parent_id, session_id FROM tasks"
            f"{f' WHERE id {_ONLY}' if only is not None else ''}",
            {"only": among(only)} if only is not None else {},
        )
    }
    resolved: dict[str, str] = {}

    for task_id in rows:
        if task_id in resolved:
            continue
        chain: list[str] = []
        visiting: set[str] = set()
        current = task_id
        while True:
            if current in resolved:
                session_id = resolved[current]
                break
            parent_id, session_id = rows[current]
            chain.append(current)
            visiting.add(current)
            if parent_id is None or parent_id not in rows or parent_id in visiting:
                break
            current = parent_id
        for node in chain:
            resolved[node] = session_id

    return resolved


def links(database: sqlite3.Connection) -> dict[str, Link | None]:
    """Where each hidden session a page's ask box keeps opens, by session id."""
    found: dict[str, Link | None] = {}
    for meeting_id, session_id in database.execute(
        "SELECT id, chat_session_id FROM meetings WHERE chat_session_id IS NOT NULL"
    ):
        found[session_id] = Link("meeting", meeting_id)
    for kind, page_id, session_id in database.execute(
        "SELECT kind, page_id, session_id FROM page_asks"
    ):
        if kind == "rolodex":
            found[session_id] = None
        elif kind == "person":
            found[session_id] = Link("person", page_id)
        else:
            found[session_id] = Link("document", page_id)
    return found


def link_of_session(
    links: dict[str, Link | None], source: str | None, session_id: str
) -> Link | None:
    """Where a session's work opens; Compose and Atlas's own sessions open nowhere."""
    if session_id in links:
        return links[session_id]
    return Link("session", session_id) if source == "chat" else None


_ENDED_RUNS = (
    " FROM (SELECT task_id, routine_id, NULL AS ended, NULL AS ended_at, NULL AS words"
    "  FROM routine_runs WHERE task_id IS NOT NULL"
    "  UNION SELECT task_id, routine_id, NULL, NULL, NULL FROM execution_cards"
    "  UNION SELECT task_id, routine_id, ended, ended_at, words FROM expired_routine_runs"
    "  WHERE task_id NOT IN (SELECT id FROM tasks)) run"
    " JOIN routines r ON r.id = run.routine_id LEFT JOIN tasks t ON t.id = run.task_id"
    " LEFT JOIN execution_cards e ON e.task_id = t.id"
    " WHERE r.id NOT LIKE 'brief:%'"
    f" AND COALESCE(t.status, run.ended) IN {TASKS.sql('finished')}"
)


def placed_runs(database: sqlite3.Connection) -> list[Placed]:
    """When each of `routine_runs` ended."""
    rows = database.execute(
        f"SELECT COALESCE(t.updated_at, run.ended_at), run.task_id{_ENDED_RUNS}"
    )
    return [Placed(at, f"{RUN}{task_id}", "did") for at, task_id in rows]


def routine_runs(database: sqlite3.Connection, only: Collection[str] | None = None) -> list[Entry]:
    """Each run of the user's routines that has ended, in its card's words when it made one; just
    the tasks of `only` when given."""
    among = "" if only is None else " AND run.task_id IN (SELECT value FROM json_each(?))"
    rows = database.execute(
        "SELECT run.task_id, r.id, r.name, COALESCE(e.title, r.name),"
        " COALESCE(t.status, run.ended), COALESCE(t.updated_at, run.ended_at),"
        " COALESCE(e.communication, t.result, run.words), e.communication IS NOT NULL, t.session_id"
        f"{_ENDED_RUNS}{among}",
        () if only is None else (json.dumps(list(only)),),
    ).fetchall()
    words = {"failed": "Didn't finish", "stopped": "Stopped"}
    return [
        Entry(
            id=f"{RUN}{task_id}",
            kind="did",
            at=at,
            text=title,
            detail=words.get(status) or line(result) or None,
            origin=f"cron:{routine_id}",
            link=Link("card", task_id) if carded else Link("routines"),
            by=By("routine", name),
            session_id=session_id,
        )
        for task_id, routine_id, name, title, status, at, result, carded, session_id in rows
    ]


def atlas_results(database: sqlite3.Connection) -> list[Entry]:
    """Each result Atlas's own work finished with (no routine of the user's ran it), which stays
    here after it leaves Home."""
    rows = database.execute(
        "SELECT c.task_id, c.title, c.communication, t.updated_at, c.origin_kind, o.origin_kind,"
        " json_extract(o.context_json, '$.why'), t.session_id"
        " FROM execution_cards c"
        " JOIN tasks t ON t.id = c.task_id"
        " LEFT JOIN proactive_observations o ON o.id = c.origin_id AND o.source = ?"
        " WHERE c.routine_id IS NULL"
        " AND c.communication IS NOT NULL AND t.status = 'completed'",
        (round_wake_ups.SOURCE,),
    ).fetchall()
    entries: list[Entry] = []
    for task_id, title, communication, at, origin_kind, started_by, why, session_id in rows:
        origin, by = _started_by(origin_kind, why, started_by)
        entries.append(
            Entry(
                id=f"result:{task_id}",
                kind="did",
                at=at,
                text=title,
                detail=line(communication) or None,
                origin=origin,
                link=Link("card", task_id),
                by=by,
                session_id=session_id,
            )
        )
    return entries


def _started_by(origin_kind: str, why: object, started_by: object) -> tuple[str, By]:
    if started_by in ("round", "tidy_up"):
        kind: ByKind = "tidy_up" if started_by == "tidy_up" else "round"
        return f"atlas:{kind}", By(kind, str(why) if why else None)
    return f"atlas:{origin_kind}", By("own")


def briefs(database: sqlite3.Connection) -> list[Entry]:
    """Each brief written, and each one being written now (live) or waiting partway."""
    rows = database.execute(
        "SELECT b.id, b.kind, b.title, b.created_at, b.body, t.status, t.session_id FROM briefs b"
        " JOIN tasks t ON t.id = b.task_id WHERE b.stale = 0"
    ).fetchall()
    entries: list[Entry] = []
    for brief_id, kind, title, at, body, status, session_id in rows:
        live: Literal["writing", "paused"] | None = None
        if not body:
            if status not in TASKS.group("unfinished"):
                continue
            live = "paused" if status == "waiting" else "writing"
        name = _BRIEF_KINDS.get(kind, "Brief")
        entries.append(
            Entry(
                id=f"doc:{brief_id}",
                kind="made",
                at=at,
                text=title,
                detail=" · ".join(part for part in (name, line(body)) if part),
                origin=f"document:{kind}",
                live=live,
                link=Link("document", brief_id),
                session_id=session_id,
            )
        )
    return entries


def files(database: sqlite3.Connection) -> list[Entry]:
    """Each finished file Atlas published: a helper's working file only once its parent handed it
    over, never a working copy the finished one was made through."""
    titles = dict(
        database.execute("SELECT id, title FROM sessions WHERE title IS NOT NULL").fetchall()
    )
    made = [
        file
        for file in published_files.list_files(database)
        if not published_files.made_by_a_helper(database, file)
    ]
    entries: list[Entry] = []
    for file in published_files.finished(database, made):
        title = titles.get(file.session_id)
        kind = _FILE_KINDS.get(file.kind, "File")
        entries.append(
            Entry(
                id=f"file:{file.id}",
                kind="made",
                at=file.created_at,
                text=published_files.title_of(file.name) if file.kind in _TITLED else file.name,
                detail=f"{kind} · from “{title}”" if title else kind,
                origin="file",
                link=Link("file", file.id),
                session_id=file.session_id,
            )
        )
    return entries


def invites(database: sqlite3.Connection) -> list[Entry]:
    """Each invite the user sent from Calendar's Find a time."""
    from atlas.store import calendar_creates

    entries: list[Entry] = []
    for request_id, meeting_id, params, at in calendar_creates.sent(database):
        asked: dict[str, object] = json.loads(params)
        title = str(asked.get("title") or "a meeting")
        listed = asked.get("attendees")
        guests = [str(g) for g in cast(list[object], listed)] if isinstance(listed, list) else []
        entries.append(
            Entry(
                id=f"invite:{request_id}",
                kind="did",
                at=at,
                text=f"Invited {_and(guests)} to “{line(title)}”"
                if guests
                else f"Put “{line(title)}” on your calendar",
                origin="calendar",
                link=Link("meeting", meeting_id) if meeting_id else None,
                out=bool(guests),
                by=By("yes"),
            )
        )
    return entries


def drafts(database: sqlite3.Connection) -> list[Entry]:
    """Each email draft Atlas saved in the user's mail when they asked, never housekeeping."""
    from atlas.store import saved_drafts

    def named(recipients: tuple[str, ...]) -> str:
        return _and([name or address for name, address in map(parseaddr, recipients)])

    return [
        Entry(
            id=f"draft:{draft.id}",
            kind="made",
            at=draft.at,
            text=f"Saved a draft to {named(draft.recipients)}: {line(draft.subject)}"
            if draft.recipients
            else f"Saved a draft: {line(draft.subject)}",
            detail=f"In the drafts of {draft.account}",
            origin="email_draft",
            link=Link("session", draft.session_id),
            by=By("asked"),
            session_id=draft.session_id,
        )
        for draft in saved_drafts.all_saved(database)
    ]


def _and(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
