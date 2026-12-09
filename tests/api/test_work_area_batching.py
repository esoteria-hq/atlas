"""Listing artifacts, written documents, and approval cards batches chat_areas lookups instead of
running one recursive query per item."""

from __future__ import annotations

import asyncio
import datetime
import hashlib
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from typing import Any, cast

from atlas.api import artifacts, card_views, written_documents
from atlas.api.contracts.artifacts import ArtifactListParams
from atlas.store import approvals, chat_areas, db, published_files, sessions, tasks


@dataclass
class _StubConnection:
    database: sqlite3.Connection


def _count_area_queries(database: sqlite3.Connection) -> list[str]:
    queries: list[str] = []

    def trace(sql: str) -> None:
        if "WITH RECURSIVE up(asked" in sql:
            queries.append(sql)

    database.set_trace_callback(trace)
    return queries


def _seed_sessions_and_files(database: sqlite3.Connection, count: int) -> list[str]:
    session_ids: list[str] = []
    areas = ("sales", "marketing", "finance", "operations", "make")
    now = 1_791_558_000.0
    for i in range(count):
        sid = f"batch-session-{i}"
        session_ids.append(sid)
        sessions.create_session(database, sid, source="chat", model="gpt-5", now=now + i)
        chat_areas.started_from(database, sid, area=areas[i % len(areas)], starter=None)
        msg_id = sessions.add_message(
            database, sid, sessions.Message("user", f"Work {i}"), now=now + i
        )
        task = tasks.begin(
            database,
            session_id=sid,
            message_id=msg_id,
            instruction=f"Work {i}",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now + i,
        )
        content = f"# Report {i}\n\nDetails for item {i}.".encode()
        file = published_files.publish(
            database,
            session_id=sid,
            task_id=task.id,
            name=f"report-{i}.md",
            content=content,
            digest=hashlib.sha256(content).hexdigest(),
            now=now + i,
        )
        published_files.mark_sent(database, [file.id], now=now + i)
    database.commit()
    return session_ids


def test_list_files_batches_chat_area_lookups() -> None:
    with closing(db.connect()) as database:
        _seed_sessions_and_files(database, 5)
        queries = _count_area_queries(database)
        result = asyncio.run(
            artifacts.list_files(
                cast(artifacts.Connection, _StubConnection(database)),
                ArtifactListParams(),
            )
        )
        database.set_trace_callback(None)

    assert len(result.files) == 5
    assert {f.area for f in result.files} == {"sales", "marketing", "finance", "operations", "make"}
    assert len(queries) <= 1, f"expected at most 1 batched chat_areas query, ran {len(queries)}"


def test_written_documents_listed_batches_chat_area_lookups() -> None:
    with closing(db.connect()) as database:
        _seed_sessions_and_files(database, 5)
        queries = _count_area_queries(database)
        today = datetime.datetime.fromtimestamp(1_791_558_000.0, datetime.UTC).date()
        docs = written_documents.listed(database, today, datetime.UTC)
        database.set_trace_callback(None)

    assert len(docs) == 5
    assert {d.area for d in docs} == {"sales", "marketing", "finance", "operations", "make"}
    assert len(queries) <= 1, f"expected at most 1 batched chat_areas query, ran {len(queries)}"


def test_cards_viewed_batches_chat_area_lookups() -> None:
    now = 1_791_558_000.0
    with closing(db.connect()) as database:
        cards: list[approvals.Card] = []
        areas = ("sales", "marketing", "finance", "operations", "sales")
        for i, area in enumerate(areas):
            sid = f"card-batch-session-{i}"
            sessions.create_session(database, sid, source="job", model="gpt-5", now=now + i)
            card = approvals.create_card(
                database,
                session_id=sid,
                tool_call_id=f"tc-batch-{i}",
                connection_id=None,
                account="dana@northwind.io",
                kind="email.send",
                payload={"to": [f"person{i}@example.com"], "subject": "Hi", "body": "Hello"},
                summary=f"Email {i}",
                now=now + i,
            )
            # Stamp session area after creation so card.area stays NULL and reads from chat.
            chat_areas.started_from(database, sid, area=area, starter=None)
            cards.append(approvals.find_card(database, card.id) or card)
        database.commit()

        queries = _count_area_queries(database)
        viewed: list[Any] = card_views.cards_viewed(database, cards, now=now + 60)
        database.set_trace_callback(None)

    assert len(viewed) == 5
    assert [v.area for v in viewed] == list(areas)
    assert len(queries) <= 1, f"expected at most 1 batched chat_areas query, ran {len(queries)}"
