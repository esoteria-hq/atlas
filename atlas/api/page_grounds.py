"""The ground of a page's suggestions, read from the engine's own store and files: who the user is,
their day, the page's subject (looked up by its id, never parsed from the page's lines;
`api.page_subjects`), what was asked there, the suggestions the user picked lately and those they
ignored there (.scratch/personal-suggestions/spec.md, decision 3). On a page with a subject the
day holds only what touches it; a list page gets the whole day. Pure reads: no model, no network.
Each part is read no larger than its count in `atlas.page_ground.CAPS`; the text the model reads
is `atlas.page_ground.render`'s."""

import re
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime, time, timedelta, tzinfo

from atlas import config
from atlas.api import written_documents
from atlas.api.contracts.page_suggestions import PageSubject, SuggestedPage
from atlas.api.history import history_messages
from atlas.api.page_subjects import Reads, Touch, item_line, meeting_line, named, reads_of
from atlas.api.page_subjects import subject_ground as subject_and_touch
from atlas.api.suggestion_events import place_of
from atlas.memory.context import line_words
from atlas.memory.layout import Target
from atlas.memory.store import BACKGROUND, BLOCK_HEADERS, PROMPT_ORDER, memory_snapshot
from atlas.page_ground import CAPS, DayGround, HistoryGround, PageGround, UserGround
from atlas.skills import catalog
from atlas.store import meetings, page_asks, rolodex_pages, sessions, suggestion_events
from atlas.store.chat_list import list_chat_sessions
from atlas.store.connections import PROVIDER_NAMES, list_connections
from atlas.store.users_name import users_name

# A memory block's ruled lines frame it in the chat's prompt and say nothing.
_RULE = "═"
# A field of the memory file's template the user hasn't filled: "- **Name:**".
_EMPTY_FIELD = re.compile(r"- \*\*[^*]+:\*\*")


def ground_of(database: sqlite3.Connection, page: SuggestedPage, *, now: datetime) -> PageGround:
    """The page's whole ground, as of `now`."""
    # One open Rolodex index for the whole ground: each read opened it alone (a lock, a git read
    # and a commit), eleven times on a seeded meeting's page, most of its 45 ms.
    with rolodex_pages.one_read():
        reads = reads_of(database, now, config.rep_timezone() or UTC)
        subject, touch = subject_and_touch(reads, page.subject, page.lines)
        return PageGround(
            user=user_ground(database),
            day=_day(reads, touch),
            subject=subject,
            history=history_ground(database, page, now=now),
        )


def user_ground(database: sqlite3.Connection) -> UserGround:
    """Who the user is: their name and own addresses, their memory as the chat's prompt shows it
    (each line its words alone), their connected apps, enabled skills and latest chats' titles."""
    connections = list_connections(database)
    return UserGround(
        name=users_name(database) or "",
        addresses=_most(
            "addresses", dict.fromkeys(c.address for c in connections if "@" in c.address)
        ),
        memory=_most("memory", _memory_lines()),
        apps=_most(
            "apps", dict.fromkeys(PROVIDER_NAMES.get(c.provider, c.provider) for c in connections)
        ),
        skills=_most("skills", _skills()),
        recent_chats=_most(
            "recent chats",
            (chat.title for chat in list_chat_sessions(database, limit=CAPS["recent chats"].count)),
        ),
    )


def day_ground(database: sqlite3.Connection, now: datetime, zone: tzinfo) -> DayGround:
    """The user's whole day: meetings still to come today, Open items due by its end, what waits
    on them in Needs you or in one of their chats (a draft with what it says), and unread
    documents."""
    return _day(reads_of(database, now, zone), None)


def history_ground(
    database: sqlite3.Connection, page: SuggestedPage, *, now: datetime
) -> HistoryGround:
    """What the user asked on the page before, newest first; the suggestions they picked lately
    anywhere, newest first; and those ignored where the page shows them
    (`suggestion_events.IGNORED`)."""
    session = _ask_session(database, page.subject) if page.subject else None
    stored = sessions.display_history(database, session) if session else []
    asked = [m.text for m in history_messages(stored) if m.role == "rep" and m.text]
    return HistoryGround(
        asked=_most("asked", reversed(asked)),
        picked=_most(
            "picked",
            suggestion_events.picked_lately(
                database, now=now.timestamp(), most=CAPS["picked"].count
            ),
        ),
        ignored=_most(
            "ignored", suggestion_events.ignored(database, place_of(page), now=now.timestamp())
        ),
    )


def _day(reads: Reads, touch: Touch | None) -> DayGround:
    """The day as of `reads.now`; with a `touch`, only what touches the page's subject and isn't
    in its ground already. What waits on the user for the subject is in the subject's ground, as
    prepared, so the day carries none. A card is on Needs you only when Needs you shows it; a
    chat's waits in that chat (`Reads.where`)."""
    local = reads.now.astimezone(reads.zone)
    ends = datetime.combine(local.date() + timedelta(days=1), time(), reads.zone)
    coming = sorted(
        (held for held in reads.calendar if reads.now <= held.start < ends),
        key=lambda held: held.start,
    )
    due = [
        item
        for item in reads.items
        if item.deadline is not None and item.deadline < ends.timestamp()
    ]
    unread = [
        doc
        for doc in written_documents.listed(reads.database, local.date(), reads.zone)
        if doc.read_at is None
    ]
    if touch is not None:
        about = {held.id: held for held in reads.calendar}
        coming = [h for h in coming if h.id not in touch.meetings and touch.joins(h)]
        due = [i for i in due if i.id not in touch.items and touch.names_item(i)]
        unread = [
            doc
            for doc in unread
            if doc.id not in touch.documents
            and doc.meeting_id not in touch.meetings
            and (
                touch.named_in(doc.title)
                or (doc.meeting_id in about and touch.meets(about[doc.meeting_id].guests))
            )
        ]
    waiting = [card for card in reads.cards if not reads.until(card)]
    return DayGround(
        today=f"{local:%A %d %B %Y}",
        meetings=_most(
            "meetings",
            (meeting_line(h, reads) for h in coming if not h.snapshot.get("declined")),
        ),
        due=_most("due", (item_line(item, reads, steps=False) for item in due)),
        needs_you=()
        if touch
        else _most("needs you", (named(c) for c in waiting if c.id not in reads.chats)),
        in_chats=()
        if touch
        else _most("needs you", (reads.card_line(c) for c in waiting if c.id in reads.chats)),
        set_aside=()
        if touch
        else _most("needs you", (reads.card_line(c) for c in reads.cards if reads.until(c))),
        unread=_most("unread", (doc.title for doc in unread)),
        of_the_subject=touch is not None,
    )


def _most(part: str, values: Iterable[str]) -> tuple[str, ...]:
    """The first of `values` with words, as many as the part sends."""
    kept: list[str] = []
    for value in values:
        if len(kept) == CAPS[part].count:
            break
        if value and value.strip():
            kept.append(value.strip())
    return tuple(kept)


def _memory_lines() -> list[str]:
    """The memory blocks' lines that say something of the user, USER.md's first, each its words
    alone: the blocks as the chat's prompt shows them, without what frames them there (their
    rules, headers and the background note), the files' template (headings, guidance, fields left
    empty), or when and where each line was learned."""
    blocks = memory_snapshot().blocks
    return [
        line_words(line)
        for target in PROMPT_ORDER
        for line in blocks[target].splitlines()
        if line.strip() and not _framing(line.strip(), target)
    ]


def _framing(line: str, target: Target) -> bool:
    return (
        line.startswith((_RULE, "#", "_", "<!--", BLOCK_HEADERS[target]))
        or line == BACKGROUND
        or _EMPTY_FIELD.fullmatch(line) is not None
    )


def _skills() -> list[str]:
    """The user's own enabled skills' names: Atlas's bundled ones say nothing of the user."""
    return [
        s.name for s in catalog.catalog() if s.enabled and not s.problem and s.origin != "bundled"
    ]


def _ask_session(database: sqlite3.Connection, subject: PageSubject) -> str | None:
    if subject.kind == "meeting":
        return meetings.chat_session(database, subject.id)
    return page_asks.session(database, subject.kind, subject.id)
