"""End-to-end delivery of curated ambient proactive findings (Wake-ups and built-in Briefs) into
Primary's persistent chat, with `primary_delivery` links exposed on execution cards and briefs."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from typing import Any
from unittest.mock import MagicMock

from atlas.api import card_scope, history, primary_proactivity
from atlas.api.contracts.events import MessagePostedPayload
from atlas.store import (
    action_reviews,
    approvals,
    comebacks,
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
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until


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

    messages = rpc.call("session.history", {"session_id": primary["session_id"]})["messages"]
    matched = [m for m in messages if m["id"] == link["message_id"]]
    assert len(matched) == 1
    assert matched[0]["role"] == "atlas"
    assert "PopSQL recommends rotating saved credentials today" in matched[0]["text"]
    assert "encrypted PopSQL credentials" in matched[0]["text"]
    assert "Rotate database passwords" in matched[0]["text"]
    assert "[BackgroundTaskCompletion]" not in matched[0]["text"]
    assert fake_openai.requests == []

    with closing(db.connect()) as database:
        assert primary_proactivity.deliver(MagicMock(), MagicMock(), database, now=now + 10.0) == 0


def test_morning_brief_delivers_to_primary_and_links_document_and_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    now = time.time()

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

    messages = rpc.call("session.history", {"session_id": primary["session_id"]})["messages"]
    matched = [m for m in messages if m["id"] == link["message_id"]]
    assert len(matched) == 1
    assert matched[0]["role"] == "atlas"
    assert "Morning brief: PopSQL credentials need rotation" in matched[0]["text"]
    assert "Tiger Data emailed at 00:49 IST" in matched[0]["text"]
    assert fake_openai.requests == []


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

    def eso_delivered() -> primary_deliveries.PrimaryDelivery | None:
        with closing(db.connect()) as database:
            return primary_deliveries.find(database, "wake-eso-922")

    delivery = until(eso_delivered)
    messages = rpc.call("session.history", {"session_id": primary["session_id"]})["messages"]
    matched = [m for m in messages if m["id"] == delivery.message_id]
    assert len(matched) == 1
    assert "ESO-922 still says In Progress" in matched[0]["text"]
    assert "Move ESO-922 to Backlog" in matched[0]["text"]
    assert card.id not in matched[0]["text"]
    assert fake_openai.requests == []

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


def test_broken_legacy_hidden_wake_is_suppressed_and_heals_on_deliver() -> None:
    now = time.time()
    with closing(db.connect()) as database:
        primary = teammates.ensure_primary(database, now=now - 600.0)
        _seed_event_card(
            database,
            task_id="wake-legacy-broken",
            title="Legacy failed wake update",
            communication="Important alert whose old wake failed with 0 assistant messages.",
            your_move="Review and acknowledge today.",
            shown_at=now - 60.0,
            scheduled_at=now - 65.0,
        )
        with transaction(database):
            broken_wake_id = sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="user",
                    content="[BackgroundTaskCompletion] legacy wake",
                    display_metadata=sessions.DisplayMetadata(hidden=True, from_atlas=True),
                ),
                now=now - 55.0,
            )
            database.execute(
                "INSERT INTO tasks(id, session_id, message_id, instruction, trigger, toolset,"
                " status, created_at, updated_at) VALUES(?, ?, ?, ?, 'chat', 'chat', 'failed',"
                " ?, ?)",
                (
                    "task-failed-wake",
                    primary.session_id,
                    broken_wake_id,
                    "[BackgroundTaskCompletion] legacy wake",
                    now - 55.0,
                    now - 50.0,
                ),
            )
            # A later posted assistant message in the same session must not disguise the broken
            # hidden wake as having produced a reply.
            sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="assistant",
                    content="Unrelated later update",
                    display_metadata=sessions.DisplayMetadata(posted=True),
                ),
                now=now - 40.0,
            )
            assert primary_deliveries.record(
                database,
                primary_deliveries.PrimaryDelivery(
                    task_id="wake-legacy-broken",
                    teammate_id=primary.id,
                    session_id=primary.session_id,
                    message_id=broken_wake_id,
                    delivered_at=now - 55.0,
                ),
            )

        assert primary_deliveries.find(database, "wake-legacy-broken") is None
        assert primary_deliveries.for_tasks(database, ["wake-legacy-broken"]) == {}
        assert primary_deliveries.delivered_to_session(database, primary.session_id) == []

        live = MagicMock()
        assert primary_proactivity.deliver(MagicMock(), live, database, now=now) == 1

        healed = primary_deliveries.find(database, "wake-legacy-broken")
        assert healed is not None
        assert healed.message_id != broken_wake_id
        assert healed.session_id == primary.session_id
        assert primary_deliveries.for_tasks(database, ["wake-legacy-broken"]) == {
            "wake-legacy-broken": healed
        }
        live.publish.assert_any_call(
            primary.session_id, MessagePostedPayload(message_id=healed.message_id)
        )

        rendered = history.history_messages(sessions.display_history(database, primary.session_id))
        matched = [m for m in rendered if m.id == healed.message_id]
        assert len(matched) == 1
        assert matched[0].role == "atlas"
        assert "Legacy failed wake update" in matched[0].text
        assert "Important alert whose old wake failed" in matched[0].text
        assert all(m.id != broken_wake_id for m in rendered)

        assert primary_proactivity.deliver(MagicMock(), live, database, now=now + 10.0) == 0
        after_retry = primary_deliveries.find(database, "wake-legacy-broken")
        assert after_retry == healed
        healed_wake = tasks.find(database, "task-failed-wake")
        assert healed_wake is not None and healed_wake.superseded
        assert comebacks.latest_shown(database, primary.session_id) is None


def test_broken_legacy_hidden_wake_with_only_private_tool_calls_heals() -> None:
    now = time.time()
    with closing(db.connect()) as database:
        primary = teammates.ensure_primary(database, now=now - 600.0)
        _seed_event_card(
            database,
            task_id="wake-legacy-webfetch",
            title="Legacy wake that only called WebFetch",
            communication="Summary was already written.",
            shown_at=now - 60.0,
            scheduled_at=now - 65.0,
        )
        with transaction(database):
            wake_id = sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="user",
                    content="[BackgroundTaskCompletion] legacy wake",
                    display_metadata=sessions.DisplayMetadata(hidden=True, from_atlas=True),
                ),
                now=now - 55.0,
            )
            sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="assistant",
                    content="",
                    tool_calls=(
                        sessions.ToolCall(
                            "call-wf-1", "WebFetch", '{"url": "https://example.com"}'
                        ),
                    ),
                    display_metadata=sessions.DisplayMetadata(private=True),
                ),
                now=now - 54.0,
            )
            sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="tool",
                    content="ok",
                    tool_call_id="call-wf-1",
                    tool_name="WebFetch",
                    display_metadata=sessions.DisplayMetadata(ok=True),
                ),
                now=now - 53.0,
            )
            primary_deliveries.record(
                database,
                primary_deliveries.PrimaryDelivery(
                    task_id="wake-legacy-webfetch",
                    teammate_id=primary.id,
                    session_id=primary.session_id,
                    message_id=wake_id,
                    delivered_at=now - 55.0,
                ),
            )

        assert primary_deliveries.find(database, "wake-legacy-webfetch") is None
        assert primary_proactivity.deliver(MagicMock(), MagicMock(), database, now=now) == 1
        healed = primary_deliveries.find(database, "wake-legacy-webfetch")
        assert healed is not None
        assert healed.message_id != wake_id


def test_valid_legacy_hidden_wake_with_assistant_reply_stays_linked_and_idempotent() -> None:
    now = time.time()
    with closing(db.connect()) as database:
        primary = teammates.ensure_primary(database, now=now - 600.0)
        _seed_event_card(
            database,
            task_id="wake-legacy-good",
            title="Legacy delivered update",
            communication="Original finding text.",
            shown_at=now - 60.0,
            scheduled_at=now - 65.0,
        )
        with transaction(database):
            wake_id = sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="user",
                    content="[BackgroundTaskCompletion] legacy wake",
                    display_metadata=sessions.DisplayMetadata(hidden=True, from_atlas=True),
                ),
                now=now - 55.0,
            )
            sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="assistant",
                    content="",
                    tool_calls=(
                        sessions.ToolCall(
                            "call-send-1",
                            "SendToUser",
                            '{"content": "Heads up: legacy finding delivered.", "end_turn": true}',
                        ),
                    ),
                    display_metadata=sessions.DisplayMetadata(private=True),
                ),
                now=now - 54.0,
            )
            sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="tool",
                    content='{"sent": true}',
                    tool_call_id="call-send-1",
                    tool_name="SendToUser",
                    display_metadata=sessions.DisplayMetadata(ok=True),
                ),
                now=now - 53.0,
            )
            expected = primary_deliveries.PrimaryDelivery(
                task_id="wake-legacy-good",
                teammate_id=primary.id,
                session_id=primary.session_id,
                message_id=wake_id,
                delivered_at=now - 55.0,
            )
            assert primary_deliveries.record(database, expected)

        assert primary_deliveries.find(database, "wake-legacy-good") == expected
        assert primary_deliveries.for_tasks(database, ["wake-legacy-good"]) == {
            "wake-legacy-good": expected
        }
        assert primary_deliveries.delivered_to_session(database, primary.session_id) == [expected]

        rendered = history.history_messages(sessions.display_history(database, primary.session_id))
        matched = [m for m in rendered if m.id == wake_id]
        assert len(matched) == 1
        assert "legacy finding delivered" in matched[0].text

        assert primary_proactivity.deliver(MagicMock(), MagicMock(), database, now=now) == 0
        assert primary_deliveries.find(database, "wake-legacy-good") == expected


def test_brief_without_communication_posts_brief_body() -> None:
    now = time.time()
    with closing(db.connect()) as database:
        primary = teammates.ensure_primary(database, now=now - 600.0)
        with transaction(database):
            database.execute(
                "INSERT OR IGNORE INTO routines"
                "(id, name, instruction, schedule, timezone, trigger_json, enabled, deleted,"
                " teammate_id, created_at) "
                "VALUES('brief:morning', 'Morning brief', 'Write morning brief', '', '', '{}',"
                " 1, 0, ?, ?)",
                (primary.id, now - 600.0),
            )
        _seed_event_card(
            database,
            task_id="brief-body-only",
            title="Morning brief",
            communication="",
            origin_kind="routine",
            routine_id="brief:morning",
            shown_at=now - 30.0,
            scheduled_at=now - 35.0,
        )
        with transaction(database):
            database.execute(
                "INSERT INTO briefs(id, kind, for_date, occurrence, title, body, task_id,"
                " skill_id, skill_version, created_at, stale) VALUES('doc-body-only', 'morning',"
                " '2026-12-21', 'day:2026-12-21', 'Morning brief', ?, 'brief-body-only',"
                " 'morning-brief', '1', ?, 0)",
                ("Three meetings today; confirm Q4 numbers before 2pm.", now - 30.0),
            )

        assert primary_proactivity.deliver(MagicMock(), MagicMock(), database, now=now) == 1
        delivery = primary_deliveries.find(database, "brief-body-only")
        assert delivery is not None
        rendered = history.history_messages(sessions.display_history(database, primary.session_id))
        matched = [m for m in rendered if m.id == delivery.message_id]
        assert len(matched) == 1
        assert "Three meetings today; confirm Q4 numbers before 2pm." in matched[0].text


def test_in_flight_legacy_wake_waits_then_heals_after_failure() -> None:
    now = time.time()
    with closing(db.connect()) as database:
        primary = teammates.ensure_primary(database, now=now - 600.0)
        _seed_event_card(
            database,
            task_id="wake-legacy-inflight",
            title="In-flight legacy wake",
            communication="Waiting on old wake task.",
            shown_at=now - 30.0,
            scheduled_at=now - 35.0,
        )
        with transaction(database):
            wake_id = sessions.add_message(
                database,
                primary.session_id,
                sessions.Message(
                    role="user",
                    content="[BackgroundTaskCompletion] legacy wake",
                    display_metadata=sessions.DisplayMetadata(hidden=True, from_atlas=True),
                ),
                now=now - 25.0,
            )
            database.execute(
                "INSERT INTO tasks(id, session_id, message_id, instruction, trigger, toolset,"
                " status, created_at, updated_at) VALUES(?, ?, ?, ?, 'chat', 'chat', 'running',"
                " ?, ?)",
                (
                    "task-inflight-wake",
                    primary.session_id,
                    wake_id,
                    "[BackgroundTaskCompletion] legacy wake",
                    now - 25.0,
                    now - 25.0,
                ),
            )
            primary_deliveries.record(
                database,
                primary_deliveries.PrimaryDelivery(
                    task_id="wake-legacy-inflight",
                    teammate_id=primary.id,
                    session_id=primary.session_id,
                    message_id=wake_id,
                    delivered_at=now - 25.0,
                ),
            )

        assert primary_deliveries.find(database, "wake-legacy-inflight") is None
        assert primary_proactivity.deliver(MagicMock(), MagicMock(), database, now=now) == 0

        with transaction(database):
            database.execute(
                "UPDATE tasks SET status = 'failed', updated_at = ? WHERE id = ?",
                (now, "task-inflight-wake"),
            )

        assert primary_proactivity.deliver(MagicMock(), MagicMock(), database, now=now + 1.0) == 1
        healed = primary_deliveries.find(database, "wake-legacy-inflight")
        assert healed is not None
        assert healed.message_id != wake_id
        assert (
            primary_deliveries.upsert(
                database,
                primary_deliveries.PrimaryDelivery(
                    task_id="wake-legacy-inflight",
                    teammate_id=primary.id,
                    session_id=primary.session_id,
                    message_id=wake_id,
                    delivered_at=now + 2.0,
                ),
            )
            is False
        )
        assert primary_deliveries.find(database, "wake-legacy-inflight") == healed


def test_old_broken_legacy_brief_omits_dead_link_in_documents(
    rpc: Rpc, clock: MovableClock
) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]
    old_at = clock.now.timestamp() - primary_proactivity.MAX_DELIVERY_AGE - 3600.0

    with closing(db.connect()) as database:
        with transaction(database):
            database.execute(
                "INSERT OR IGNORE INTO routines"
                "(id, name, instruction, schedule, timezone, trigger_json, enabled, deleted,"
                " teammate_id, created_at) "
                "VALUES('brief:morning', 'Morning brief', 'Write morning brief', '', '', '{}',"
                " 1, 0, ?, ?)",
                (primary["id"], old_at),
            )
        _seed_event_card(
            database,
            task_id="brief-old-broken",
            title="Old morning brief",
            communication="Old brief summary.",
            origin_kind="routine",
            routine_id="brief:morning",
            shown_at=old_at,
            scheduled_at=old_at - 5.0,
        )
        with transaction(database):
            database.execute(
                "INSERT INTO briefs(id, kind, for_date, occurrence, title, body, task_id,"
                " skill_id, skill_version, created_at, stale) VALUES('doc-old-broken', 'morning',"
                " '2026-12-20', 'day:2026-12-20', 'Old morning brief', 'Old brief body.',"
                " 'brief-old-broken', 'morning-brief', '1', ?, 0)",
                (old_at,),
            )
            broken_wake_id = sessions.add_message(
                database,
                primary["session_id"],
                sessions.Message(
                    role="user",
                    content="[BackgroundTaskCompletion] old broken wake",
                    display_metadata=sessions.DisplayMetadata(hidden=True, from_atlas=True),
                ),
                now=old_at + 1.0,
            )
            primary_deliveries.record(
                database,
                primary_deliveries.PrimaryDelivery(
                    task_id="brief-old-broken",
                    teammate_id=primary["id"],
                    session_id=primary["session_id"],
                    message_id=broken_wake_id,
                    delivered_at=old_at + 1.0,
                ),
            )

    docs = {d["id"]: d for d in rpc.call("document.list")["documents"]}
    assert docs["doc-old-broken"]["primary_delivery"] is None
    detail = rpc.call("document.get", {"id": "doc-old-broken"})["document"]
    assert detail["primary_delivery"] is None
