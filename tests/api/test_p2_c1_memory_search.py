"""P2-C1: FTS5 RecallMemory, SearchPastChats date/source filters, and ReadTrail query."""

from __future__ import annotations

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime

from atlas.memory import daily, learnings
from atlas.memory.store import MemoryStore
from atlas.store import db, sessions
from atlas.tools import session_search, trail_read
from atlas.tools.registry import ToolContext
from tests.api import trail_records as seed


def _context(database: object, session_id: str, now: datetime) -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(session_id=session_id, clock=lambda: now),
        database=database,  # pyright: ignore[reportArgumentType] - test passes sqlite connection
        clock=lambda: now,
    )


def test_recall_memory_uses_fts5_stemming_date_filters_and_provenance() -> None:
    d1 = datetime(2026, 3, 10, 9, 0, tzinfo=UTC)
    d2 = datetime(2026, 5, 20, 14, 0, tzinfo=UTC)
    said1 = daily.Said(
        where="chat",
        words="Acme renewal contract runs through Q4",
        at=d1,
        message_id="11",
        session_id="sess-mar",
        status="you_said",
    )
    said2 = daily.Said(
        where="chat",
        words="Globex enterprise pricing agreed at 50k",
        at=d2,
        message_id="22",
        session_id="sess-may",
        status="you_said",
    )
    MemoryStore(said=lambda: said1, clock=lambda: d1).add(
        "memory", "Acme renewal contract runs through Q4.", "Facts"
    )
    MemoryStore(said=lambda: said2, clock=lambda: d2).add(
        "memory", "Globex enterprise pricing agreed at 50k.", "Facts"
    )

    found = learnings.search("renewing", 10, forgotten=lambda _: False)
    assert any("Acme renewal" in item["fact"] for item in found)
    acme = next(item for item in found if "Acme renewal" in item["fact"])
    assert acme["session_id"] == "sess-mar"
    assert acme["message_id"] == "11"

    may_only = learnings.search(
        "pricing", 10, forgotten=lambda _: False, since=datetime(2026, 5, 1, tzinfo=UTC).date()
    )
    assert len(may_only) == 1
    assert "Globex" in may_only[0]["fact"]
    none_in_may = learnings.search(
        "renewing", 10, forgotten=lambda _: False, since=datetime(2026, 5, 1, tzinfo=UTC).date()
    )
    assert none_in_may == []


def test_search_past_chats_filters_by_date_range_and_source() -> None:
    t_old = datetime(2026, 4, 1, 10, 0, tzinfo=UTC)
    t_new = datetime(2026, 6, 15, 10, 0, tzinfo=UTC)
    with closing(db.connect()) as database:
        sessions.create_session(
            database, "chat-old", source="chat", model="gpt-5", now=t_old.timestamp()
        )
        sessions.add_message(
            database,
            "chat-old",
            sessions.Message(role="user", content="Pricing decision for Acme"),
            now=t_old.timestamp(),
        )
        sessions.create_session(
            database, "job-new", source="job", model="gpt-5", now=t_new.timestamp()
        )
        sessions.add_message(
            database,
            "job-new",
            sessions.Message(role="user", content="Pricing check for Acme"),
            now=t_new.timestamp(),
        )
        sessions.create_session(
            database, "current", source="chat", model="gpt-5", now=t_new.timestamp()
        )
        ctx = _context(database, "current", t_new)

        only_jobs = json.loads(
            asyncio.run(session_search.session_search({"query": "Pricing", "source": "job"}, ctx))
        )
        assert [r["session_id"] for r in only_jobs["results"]] == ["job-new"]

        only_april = json.loads(
            asyncio.run(
                session_search.session_search(
                    {"query": "Pricing", "since": "2026-04-01", "until": "2026-04-30"}, ctx
                )
            )
        )
        assert [r["session_id"] for r in only_april["results"]] == ["chat-old"]

        browsed_chats = json.loads(
            asyncio.run(session_search.session_search({"source": "chat"}, ctx))
        )
        assert [r["session_id"] for r in browsed_chats["results"]] == ["chat-old"]


def test_read_trail_filters_actions_by_fts5_query() -> None:
    now = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
    with closing(db.connect()) as database:
        session = seed.chat(database, "Trail chat", now=now.timestamp() - 60)
        seed.decided(
            database,
            session,
            "email.send",
            {
                "to": ["dana@acme.com"],
                "cc": [],
                "bcc": [],
                "subject": "Quarterly invoice",
                "body": "Attached is the renewal invoice.",
                "thread_id": None,
                "attachments": [],
            },
            now=now.timestamp() - 30,
        )
        seed.decided(
            database,
            session,
            "email.send",
            {
                "to": ["bob@globex.com"],
                "cc": [],
                "bcc": [],
                "subject": "Lunch tomorrow",
                "body": "See you at noon.",
                "thread_id": None,
                "attachments": [],
            },
            now=now.timestamp() - 20,
        )

        ctx = _context(database, session, now)
        matched = json.loads(trail_read.read_trail({"query": "renewing invoice"}, ctx))
        assert matched["count"] == 1
        assert matched["records"][0]["subject"] == "Quarterly invoice"
