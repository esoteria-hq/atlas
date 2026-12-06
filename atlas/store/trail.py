"""The Trail's records kept in the store, each source read whole and worded for What Atlas did:
routine runs, briefs and published files. A chat reply is no record: the month's answers are
cards (`month_worth.ANSWERED`). Decided cards are `trail_cards`'s; the
Rolodex's readings and the pages they updated `trail_rolodex`'s; memory changes are the memory
log's.
The LLM wiki's log is never read here, since the app never shows it (ADR
2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md). No network and no model."""

import json
import sqlite3
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Literal, cast

from atlas.store import published_files, rolodex_pages, round_wake_ups
from atlas.store.briefs import plain
from atlas.store.lifecycles import TASKS
from atlas.store.worth import Worth
from atlas.work_areas import WorkArea

type Kind = Literal["made", "did", "learned"]
# A record's Undo: the user can press it, or it took.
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

# A Rolodex day names this many people a row each; the rest share one row (`trail_rolodex`).
PEOPLE_A_DAY = 3
# The longest an answer's words or a detail runs.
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
# A Doc or Canvas is named by its title, never its file's name (`Plan.doc.md`).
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
    # False for a card that changed only what the user keeps with Atlas (a Rolodex delete): no
    # figure, researched or the user's, goes with it.
    worth_shown: bool = True
    # A card that went and changed only what the user keeps with Atlas: done for the user, it
    # opens its receipt, which names the other pages it changed (`changed`: a delete's ties).
    done: bool = False
    changed: tuple[str, ...] = ()
    sent: Sent | None = None
    run: Run | None = None
    # A card Atlas carried out with nobody deciding it, which went: one of Home's Results.
    went_without_card: bool = False
    # The yes word a decided card's yes said, where the store knows it (an invite's Accept).
    yes: str | None = None
    # How many things the one record stands for: a Rolodex row for the rest of a day's pages
    # covers each of them.
    covers: int = 1
    # The task whose work it was, where the store knows it; a Wake-up's end reads its Results by
    # it (`wake_up_ends`).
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


def routine_tasks(database: sqlite3.Connection) -> dict[str, tuple[str, str]]:
    """Every task a routine ran, delegated ones too, by task id: (the routine's id, its name)."""
    rows = database.execute(
        "WITH RECURSIVE tree(task_id, routine_id) AS ("
        " SELECT task_id, routine_id FROM routine_runs WHERE task_id IS NOT NULL"
        " UNION SELECT task_id, routine_id FROM execution_cards"
        " UNION SELECT t.id, tree.routine_id FROM tasks t JOIN tree ON t.parent_id = tree.task_id)"
        " SELECT tree.task_id, r.id, r.name FROM tree JOIN routines r ON r.id = tree.routine_id"
    )
    return {str(task): (str(routine), str(name)) for task, routine, name in rows}


def atlas_tasks(database: sqlite3.Connection) -> set[str]:
    """Every task of work Atlas started itself (`execution_cards.atlas_initiated`: an event, a
    connection review, an Open item's check or a round), delegated ones too."""
    rows = database.execute(
        "WITH RECURSIVE tree(task_id) AS ("
        " SELECT task_id FROM execution_cards WHERE origin_kind IN ('event', 'connection', 'check',"
        " 'follow')"
        " UNION SELECT id FROM tasks WHERE trigger = 'round'"
        " UNION SELECT t.id FROM tasks t JOIN tree ON t.parent_id = tree.task_id)"
        " SELECT task_id FROM tree"
    )
    return {str(task) for (task,) in rows}


@dataclass(frozen=True)
class Place:
    """Where a session's work was asked, in words ("On Priya Shah's page"), and the page its row
    opens."""

    words: str
    link: Link | None


def places(database: sqlite3.Connection) -> dict[str, Place]:
    """The hidden sessions a page's ask box keeps, by session id: a meeting's (its page), a
    person's page and a brief's (`page_asks`)."""
    found: dict[str, Place] = {}
    for meeting_id, session_id, snapshot in database.execute(
        "SELECT id, chat_session_id, snapshot FROM meetings WHERE chat_session_id IS NOT NULL"
    ):
        title = str(json.loads(snapshot).get("title") or "").strip()
        found[session_id] = Place(_on_meeting(title), Link("meeting", meeting_id))
    for kind, page_id, session_id in database.execute(
        "SELECT kind, page_id, session_id FROM page_asks"
    ):
        if kind == "rolodex":
            found[session_id] = Place(_on_rolodex_page(page_id), None)
        elif kind == "person":
            # An ask on the old person screen, by a Rolodex id no page keeps.
            found[session_id] = Place("On their page", Link("person", page_id))
        else:
            found[session_id] = Place(_on_brief(database, page_id), Link("document", page_id))
    return found


def place_of_session(places: dict[str, Place], source: str | None, session_id: str) -> Place:
    """Where a session's work opens: a page's ask on its page, a chat as itself; Compose and
    Atlas's own sessions are opened nowhere."""
    if session_id in places:
        return places[session_id]
    return Place("In chat", Link("session", session_id) if source == "chat" else None)


def _on_meeting(title: str) -> str:
    if not title:
        return "On the meeting's page"
    return f"On the {title}" if title.lower().endswith("meeting") else f"On the {title} meeting"


def _on_rolodex_page(path: str) -> str:
    """ "On Priya Shah's page", by the name the Rolodex's index has for the page."""
    page = rolodex_pages.indexed(path)
    return f"On {page.name}'s page" if page else "On their page"


def _on_brief(database: sqlite3.Connection, brief_id: str) -> str:
    row = database.execute("SELECT kind, title FROM briefs WHERE id = ?", (brief_id,)).fetchone()
    if row is None:
        return "On a document"
    kind, title = row
    about = str(title).partition(": ")[2]
    if kind == "morning":
        return "On your morning brief"
    if about:
        return f"On the write-up of {about}" if kind == "post" else f"On the brief for {about}"
    return "On a meeting's brief"


def routine_runs(database: sqlite3.Connection) -> list[Entry]:
    """Each run of the rep's routines that has ended, in its card's words when it made one (its
    row opens the card); the built-in brief routines' runs are their briefs. A quiet run whose
    task expired with Atlas's finished work reads as `expired_routine_runs` kept it
    (`finished_work.outlive`)."""
    rows = database.execute(
        "SELECT run.task_id, r.id, r.name, COALESCE(e.title, r.name),"
        " COALESCE(t.status, run.ended), COALESCE(t.updated_at, run.ended_at),"
        " COALESCE(e.communication, t.result, run.words), e.communication IS NOT NULL, t.session_id"
        " FROM (SELECT task_id, routine_id, NULL AS ended, NULL AS ended_at, NULL AS words"
        "  FROM routine_runs WHERE task_id IS NOT NULL"
        "  UNION SELECT task_id, routine_id, NULL, NULL, NULL FROM execution_cards"
        "  UNION SELECT task_id, routine_id, ended, ended_at, words FROM expired_routine_runs"
        "  WHERE task_id NOT IN (SELECT id FROM tasks)) run"
        " JOIN routines r ON r.id = run.routine_id LEFT JOIN tasks t ON t.id = run.task_id"
        " LEFT JOIN execution_cards e ON e.task_id = t.id"
        " WHERE r.id NOT LIKE 'brief:%'"
        f" AND COALESCE(t.status, run.ended) IN {TASKS.sql('finished')}"
    ).fetchall()
    words = {"failed": "Didn't finish", "stopped": "Stopped"}
    return [
        Entry(
            id=f"run:{task_id}",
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
    """Each result Atlas's own work finished with (no routine of the rep's ran it), which stays
    here after it leaves Home; its row opens the card. Its origin says what started the work
    (`atlas:check`, an Open item's check; `atlas:event`, a change an app told of; `atlas:round`,
    the hourly round, whose one-line reason is its `by`'s name; `atlas:tidy_up`, the hourly
    tidy-up redoing a card, with what changed; …), so What Atlas did can sum it in words. A
    round's or tidy-up's Wake-up's card keeps the event origin; its observation says which, and
    its say-so is that run's (`by` kind "round" or "tidy_up"), not Atlas's alone."""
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
    """What started Atlas's own work, as its origin and its say-so: the hourly round or the hourly
    tidy-up (`started_by`, its observation's origin), named with its one-line reason, or the
    card's own origin with Atlas alone."""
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
    """Each finished file Atlas published, with the chat it was made in when that chat has a
    title: a helper's working file only once its parent handed it over
    (`published_files.hand_over`), and never a working copy the finished one was made through
    (`published_files.finished`)."""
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
    """Each invite the rep sent from Calendar's Find a time (`calendar_creates`), on their say-so:
    who it went to and the meeting, which its row opens (live 2026-10-20 such an invite left no
    record)."""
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
    """Each email draft Atlas saved in the rep's mail when they asked: something it wrote for
    them, never housekeeping, with who it's for by name and its subject, opening the chat it was
    asked in."""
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
    """ "a, b and c"."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
