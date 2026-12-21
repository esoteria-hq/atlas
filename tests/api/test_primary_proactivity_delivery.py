"""End-to-end delivery of curated ambient proactive findings (Wake-ups and built-in Briefs) into
Primary's persistent chat, with `primary_delivery` links exposed on execution cards and briefs."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from typing import Any
from unittest.mock import MagicMock

from atlas.api import card_scope, primary_proactivity
from atlas.store import (
    action_reviews,
    approvals,
    coordinator_reports,
    db,
    execution_attention,
    execution_cards,
    primary_deliveries,
    sessions,
    tasks,
    teammates,
)
from atlas.store.db import transaction
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until


def _request_text(request: dict[str, Any]) -> str:
    return json.dumps(request, ensure_ascii=False)


def _has_text(needle: str) -> Callable[[dict[str, Any]], bool]:
    return lambda request: needle in _request_text(request)


def _seed_event_card(
    database: sqlite3.Connection,
    *,
    task_id: str,
    title: str,
    communication: str,
    your_move: str = "",
    status: str = "completed",
    visible: int = 1,
    shown_at: float | None = 1_700_000_100.0,
    scheduled_at: float = 1_700_000_050.0,
    origin_kind: str = "event",
    routine_id: str | None = None,
) -> str:
    session_id = f"sess-{task_id}"
    with transaction(database):
        sessions.create_session(
            database, session_id, source="event", model="gpt-5.4", now=scheduled_at
        )
        msg_id = sessions.add_message(
            database, session_id, sessions.Message("user", title), now=scheduled_at
        )
        database.execute(
            "INSERT INTO tasks(id, session_id, message_id, instruction, trigger, toolset, status,"
            " created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task_id,
                session_id,
                msg_id,
                title,
                "event" if routine_id is None else "job",
                "wake_up" if routine_id is None else "brief",
                status,
                scheduled_at,
                scheduled_at,
            ),
        )
        database.execute(
            "INSERT INTO execution_cards(task_id, routine_id, title, scheduled_at, visible,"
            " origin_kind, origin_id, communication, shown_at, your_move)"
            " VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                task_id,
                routine_id,
                title,
                scheduled_at,
                visible,
                origin_kind,
                f"obs-{task_id}",
                communication,
                shown_at,
                your_move,
            ),
        )
    return session_id


def test_wakeup_delivers_once_to_primary_and_links_execution_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    now = time.time()

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "content": (
                    "Tiger Data emailed about PopSQL saved credentials being copied. "
                    "Rotate your database passwords and AI API keys today."
                ),
                "end_turn": True,
            },
            call_id="call-primary-popsql",
        ),
        when=_has_text("PopSQL recommends rotating saved credentials today"),
    )

    with closing(db.connect()) as database:
        _seed_event_card(
            database,
            task_id="wake-popsql",
            title="PopSQL recommends rotating saved credentials today",
            communication="Tiger Data says an attacker copied encrypted PopSQL credentials.",
            your_move="Rotate database passwords and API keys stored in PopSQL today.",
            shown_at=now,
            scheduled_at=now - 5.0,
        )

    def delivered() -> dict[str, Any] | None:
        listed = rpc.call("execution.list")["cards"]
        for card in listed:
            if card["id"] == "wake-popsql" and card["primary_delivery"] is not None:
                return card
        return None

    card = until(delivered)
    link = card["primary_delivery"]
    assert link["teammate_id"] == primary["id"]
    assert link["session_id"] == primary["session_id"]
    assert isinstance(link["message_id"], int)

    def primary_spoke() -> list[dict[str, Any]] | None:
        history = rpc.call("session.history", {"session_id": primary["session_id"]})["messages"]
        matched = [
            m
            for m in history
            if m["id"] == link["message_id"] and "PopSQL saved credentials" in m["text"]
        ]
        return matched or None

    spoke = until(primary_spoke)
    assert len(spoke) == 1

    # Running the pass again must be strictly idempotent (no duplicate Primary turn).
    with closing(db.connect()) as database:
        assert primary_proactivity.deliver(MagicMock(), MagicMock(), database, now=now + 10.0) == 0


def test_morning_brief_delivers_to_primary_and_links_document_and_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    now = time.time()

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "content": "Morning brief: Rotate PopSQL credentials before 8:30 PM IST.",
                "end_turn": True,
            },
            call_id="call-primary-brief",
        ),
        when=_has_text("Morning brief: PopSQL credentials need rotation"),
    )

    with closing(db.connect()) as database:
        with transaction(database):
            database.execute(
                "INSERT OR IGNORE INTO routines"
                "(id, name, instruction, schedule, timezone, trigger_json, enabled, deleted,"
                " teammate_id, created_at) "
                "VALUES('brief:morning', 'Morning brief', 'Write morning brief', '', '', '{}',"
                " 1, 0, ?, ?)",
                (primary["id"], now),
            )
        _seed_event_card(
            database,
            task_id="brief-morning-1",
            title="Morning brief: PopSQL credentials need rotation",
            communication="Tiger Data emailed at 00:49 IST; rotate credentials today.",
            your_move="Rotate credentials saved in PopSQL.",
            origin_kind="routine",
            routine_id="brief:morning",
            shown_at=now,
            scheduled_at=now - 5.0,
        )
        with transaction(database):
            database.execute(
                "INSERT INTO briefs(id, kind, for_date, occurrence, title, body, task_id,"
                " skill_id, skill_version, created_at, stale) VALUES(?, 'morning',"
                " '2026-12-21', 'day:2026-12-21', ?, ?, 'brief-morning-1', 'morning-brief',"
                " '1', ?, 0)",
                (
                    "doc-brief-1",
                    "Morning brief: PopSQL credentials need rotation",
                    "Top priority today: rotate PopSQL saved credentials.",
                    now,
                ),
            )
            coordinator_reports.report(database, "brief-morning-1", "done", now)
            coordinator_reports.decide(database, "brief-morning-1", "show", "", now)

    def brief_linked() -> dict[str, Any] | None:
        docs = rpc.call("document.list")["documents"]
        for doc in docs:
            if doc["id"] == "doc-brief-1" and doc["primary_delivery"] is not None:
                return doc
        return None

    doc = until(brief_linked)
    link = doc["primary_delivery"]
    assert link["teammate_id"] == primary["id"]
    assert link["session_id"] == primary["session_id"]

    cards = {c["id"]: c for c in rpc.call("execution.list")["cards"]}
    assert cards["brief-morning-1"]["primary_delivery"] == link

    def brief_spoke() -> bool:
        history = rpc.call("session.history", {"session_id": primary["session_id"]})["messages"]
        return any(m["id"] == link["message_id"] and "Morning brief" in m["text"] for m in history)

    until(brief_spoke)


def _seed_excluded_cards(
    database: sqlite3.Connection,
    *,
    primary_created_at: float,
    specialist_id: str,
    now: float,
) -> tuple[str, ...]:
    _seed_event_card(
        database,
        task_id="wake-quiet",
        title="Canva promo",
        communication="",
        visible=0,
        shown_at=None,
        scheduled_at=now - 5.0,
    )
    _seed_event_card(
        database,
        task_id="wake-status",
        title="Atlas stopped watching Gmail",
        communication="Reconnect Gmail.",
        shown_at=now,
        scheduled_at=now - 5.0,
    )
    with transaction(database):
        execution_cards.status_card(database, "wake-status")
    _seed_event_card(
        database,
        task_id="wake-dismissed",
        title="Old dismissed finding",
        communication="User already dismissed this.",
        shown_at=now,
        scheduled_at=now - 5.0,
    )
    with transaction(database):
        execution_attention.dismiss(database, "wake-dismissed", now=now)
    _seed_event_card(
        database,
        task_id="wake-historical",
        title="Week-old historical finding",
        communication="Before Primary was created.",
        shown_at=primary_created_at - 3600.0,
        scheduled_at=primary_created_at - 3600.0,
    )
    with transaction(database):
        database.execute(
            "INSERT INTO routines(id, name, instruction, schedule, timezone, trigger_json,"
            " enabled, deleted, teammate_id, created_at) "
            "VALUES('r-juon', 'Daily calendar', 'Check calendar', '0 9 * * *', '', '{}',"
            " 1, 0, ?, ?)",
            (specialist_id, now),
        )
    _seed_event_card(
        database,
        task_id="routine-juon-1",
        title="Monday calendar rundown",
        communication="One meeting at 10:30 PM.",
        origin_kind="routine",
        routine_id="r-juon",
        shown_at=now,
        scheduled_at=now - 5.0,
    )
    return (
        "wake-quiet",
        "wake-status",
        "wake-dismissed",
        "wake-historical",
        "routine-juon-1",
    )


def test_waiting_wakeup_keeps_approval_on_needs_you_and_filters_noise(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    now = time.time()

    specialist = rpc.call(
        "teammate.create",
        {"name": "juon", "label": "Calendar", "description": "Calendar specialist"},
    )["teammate"]

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {
                "content": "PR #282 closed without merging; approve moving ESO-922 to Backlog.",
                "end_turn": True,
            },
            call_id="call-primary-eso",
        ),
        when=_has_text("ESO-922 still says In Progress"),
    )

    with closing(db.connect()) as database:
        wake_sess = _seed_event_card(
            database,
            task_id="wake-eso-922",
            title="ESO-922 still says In Progress",
            communication="PR #282 closed without merging.",
            status="waiting",
            shown_at=now,
            scheduled_at=now - 5.0,
        )
        card = approvals.create_card(
            database,
            session_id=wake_sess,
            tool_call_id="call-move-eso",
            kind="tool.action",
            account="linear",
            connection_id="conn-linear",
            summary="Move ESO-922 to Backlog",
            payload={"tool": "linear_update_issue", "arguments": {"issue": "ESO-922"}},
            now=now,
        )
        with transaction(database):
            wake_task = tasks.find(database, "wake-eso-922")
            assert wake_task is not None
            action_reviews.bind(database, card.id, wake_task)
        excluded_ids = _seed_excluded_cards(
            database,
            primary_created_at=primary["created_at"],
            specialist_id=specialist["id"],
            now=now,
        )

    def eso_delivered() -> bool:
        with closing(db.connect()) as database:
            return primary_deliveries.find(database, "wake-eso-922") is not None

    until(eso_delivered)

    with closing(db.connect()) as database:
        kept = approvals.find_card(database, card.id)
        assert kept is not None
        assert kept.session_id == wake_sess
        assert card_scope.places(database, [kept])[card.id] == "needs you"
        assert card.id in execution_cards.reviews(database, "wake-eso-922")
        for excluded in excluded_ids:
            assert primary_deliveries.find(database, excluded) is None


def test_no_primary_teammate_is_a_noop() -> None:
    now = time.time()
    with closing(db.connect()) as database:
        assert teammates.get_primary(database) is None
        _seed_event_card(
            database,
            task_id="wake-no-primary",
            title="Finding without Primary",
            communication="Nobody is seeded yet.",
            shown_at=now,
            scheduled_at=now - 5.0,
        )
        assert primary_proactivity.deliver(MagicMock(), MagicMock(), database, now=now) == 0
        assert primary_deliveries.find(database, "wake-no-primary") is None
