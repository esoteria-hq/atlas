"""A seeded store for the ground of a page's suggestions: Dana Kim at Keel Marine, meetings with
her, Open items, a written-up call with its promises, briefs and cards waiting on Needs you."""

import json
import sqlite3
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from atlas.api.contracts.page_suggestions import PageSubject, SuggestedPage
from atlas.store import approvals, brief_titles, meetings, open_items, write_ups
from atlas.store.db import transaction
from atlas.store.write_ups import Promise, WriteUpParts
from tests.api.document_records import work
from tests.api.rolodex_page_seeds import page

NOW = datetime(2026, 11, 18, 10, tzinfo=UTC)
DANA_HANDLE = "dana@keelmarine.com"


def seed_dana(**more: Any) -> None:
    page("companies/keel-marine.md", name="Keel Marine")
    page(
        "people/dana-kim.md",
        "Asked for the renewal terms in writing.",
        name="Dana Kim",
        handles=[DANA_HANDLE],
        company="companies/keel-marine",
        title="Head of Operations",
        relationship="client",
        last_touch="2026-11-10",
        waiting_on_user=True,
        owes=[
            {
                "who": "user",
                "what": "send the renewal terms",
                "due": "2026-11-20",
                "source": "raw/2026/11/gm-1.md",
            }
        ],
        **more,
    )


def a_meeting(
    database: sqlite3.Connection,
    title: str,
    start: datetime,
    *guests: str,
    minutes: int = 30,
    agenda: str = "",
) -> str:
    snapshot = {
        "title": title,
        "start": start.isoformat(),
        "end": (start + timedelta(minutes=minutes)).isoformat(),
        "attendees": ["me@example.com", *guests],
        "agenda": agenda,
    }
    saved = meetings.save_meeting(
        database,
        snapshot,
        connection_id="google-1",
        calendar_id="primary",
        event_id=uuid.uuid4().hex,
    )
    return str(saved["id"])


def a_page(subject: PageSubject | None, *lines: str) -> SuggestedPage:
    return SuggestedPage(kind="page", title="A page", lines=list(lines), subject=subject)


def item_due(
    database: sqlite3.Connection, text: str, deadline: datetime, people: tuple[str, ...] = ()
) -> None:
    open_items.add(
        database,
        {
            "goal_key": uuid.uuid4().hex,
            "text": text,
            "done_when": "It is done.",
            "next": "Do it.",
            "waiting_on": "user",
            "people": list(people),
            "deadline": deadline.timestamp(),
        },
        evidence="Asked for.",
        task_id="",
        now=(deadline - timedelta(days=1)).timestamp(),
    )


def a_brief(
    database: sqlite3.Connection, kind: str, meeting_id: str | None, named: str, body: str
) -> str:
    """A brief of `kind` (morning, pre or post) Atlas finished, titled as Atlas titles it: a
    morning brief by its headline `named`, a meeting's by its meeting's name `named`; its id."""
    task = work("event", f"Write the {kind} brief", NOW)
    identity = uuid.uuid4().hex
    meeting_title = None if kind == "morning" else named
    title = named if meeting_title is None else brief_titles.title(kind, meeting_title)
    with transaction(database):
        database.execute(
            "INSERT INTO briefs(id,kind,occurrence,meeting_id,for_date,title,meeting_title,"
            "created_at,task_id,skill_id,skill_version,body,transcript_json)"
            " VALUES(?,?,?,?,?,?,?,?,?,'s','1',?,?)",
            (
                identity,
                kind,
                identity,
                meeting_id,
                "2026-11-18",
                title,
                meeting_title,
                NOW.timestamp(),
                task.id,
                body,
                json.dumps([]),
            ),
        )
    return identity


SAID = (
    Promise("user", "Dana", "Send the terms", "I'll send", None, "2026-11-20", "atlas", None),
    Promise("theirs", "Dana", "Take it to the board", "I'll take", None, None, None, None),
)


def written_up(
    database: sqlite3.Connection,
    meeting_id: str,
    body: str,
    promises: tuple[Promise, ...] = SAID,
) -> str:
    """A finished write-up of the meeting, read into parts with `promises`; its id."""
    identity = a_brief(database, "post", meeting_id, "Keel renewal", body)
    parts = WriteUpParts(identity, "Dana wants terms.", [], [], list(promises), [])
    write_ups.keep(database, meeting_id, parts, now=NOW.timestamp())
    return identity


def drafted(summary: str) -> str:
    """A draft `a_draft` made with its body left as it is, as the ground names it: its heading and
    what it says."""
    return f'{summary}; it says: subject "{summary}", body "Here."'


def a_draft(
    database: sqlite3.Connection, to: str, summary: str, body: str = "Here.", *, chat: str = ""
) -> approvals.Card:
    """An email to `to` Atlas drafted in its own work, waiting on Needs you, or, given a `chat`,
    in the chat of that title (a chat's cards stay in that chat): its card."""
    task = work("chat", chat, NOW) if chat else work("job", summary, NOW)
    return approvals.create_card(
        database,
        session_id=task.session_id,
        tool_call_id=uuid.uuid4().hex,
        connection_id=None,
        account="me@example.com",
        kind="email.send",
        payload={"to": [to], "subject": summary, "body": body},
        summary=summary,
        now=NOW.timestamp(),
    )
