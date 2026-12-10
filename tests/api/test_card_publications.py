"""Primary approval events retain replay; coalesced invalidations refresh canonical peer words."""

import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.api.card_lists import cards_waiting
from atlas.api.card_publications import CardPublications
from atlas.api.contracts.approvals import CardRateLimited
from atlas.api.contracts.page_changes import PagesChangedPayload
from atlas.api.event_buffers import Outbox
from atlas.api.live_sessions import LiveSessions
from atlas.store import approval_attention, approvals, db
from atlas.store.db import transaction
from atlas.store.event_numbers import StoredEventNumbers
from tests.api.rpc import Json, Rpc
from tests.api.test_row_titles import draft


def publisher(database: sqlite3.Connection) -> tuple[LiveSessions, CardPublications]:
    live = LiveSessions(numbers=StoredEventNumbers(database))
    published = CardPublications(database, live, lambda: datetime(2026, 11, 14, tzinfo=UTC))
    live.approvals = published
    return live, published


def events(live: LiveSessions, session_id: str) -> list[dict[str, Any]]:
    session = live.get(session_id)
    return (
        [
            event.payload
            for event in session.events_since(0) or []
            if event.type in {"approval.request", "approval.update"}
        ]
        if session
        else []
    )


def watch(live: LiveSessions) -> Outbox:
    client = Outbox(live.buffers)
    live.connect(client)
    return client


def invalidated(client: Outbox, *primary_ids: str) -> None:
    for card_id in primary_ids:
        frame = asyncio.run(client.next_frame())
        assert frame is not None
        event = json.loads(frame)["params"]
        assert event["type"] in {"approval.request", "approval.update"}
        assert event["payload"]["card"]["id"] == card_id
    frame = asyncio.run(client.next_frame())
    assert frame is not None
    event = json.loads(frame)["params"]
    assert event["type"] == "pages.changed"
    assert PagesChangedPayload.model_validate(event["payload"]).pages == ["approvals"]


def answer_first(rpc: Rpc, request: int) -> Json:
    frame = rpc.frame()
    while frame.get("method") == "event":
        event = frame["params"]
        assert event["type"] in {
            "financial.changed",
            "connections.changed",
            "routines.changed",
            "pages.changed",
        }
        assert event["type"] != "pages.changed" or "approvals" not in event["payload"]["pages"]
        frame = rpc.frame()
    assert frame.get("id") == request
    return frame


def listed(database: sqlite3.Connection, card_id: str) -> str:
    return next(card.row_title for card in cards_waiting(database, now=2) if card.id == card_id)


def test_arrival_and_departure_update_changed_peers_with_current_list_titles() -> None:
    with closing(db.connect()) as database:
        live, published = publisher(database)
        acme = draft(database, "Slack to #deals: Acme pilot update")
        published.request(acme.id)
        assert listed(database, acme.id) == "Post in #deals"
        globex = draft(database, "Slack to #deals: Globex renewal note")
        client = watch(live)

        published.request(globex.id)
        invalidated(client, globex.id)

        assert listed(database, acme.id) == "Post in #deals: Acme pilot update"
        assert listed(database, globex.id) == "Post in #deals: Globex renewal note"
        before = len(events(live, acme.session_id))
        published.update(globex.id)
        invalidated(client, globex.id)
        assert len(events(live, acme.session_id)) == before
        approvals.dismiss(database, globex.id, now=3)
        published.update(globex.id)
        invalidated(client, globex.id)
        assert listed(database, acme.id) == "Post in #deals"


def test_edit_updates_former_and_new_peers_in_the_same_publication() -> None:
    with closing(db.connect()) as database:
        live, published = publisher(database)
        acme = draft(database, "Slack to #deals: Acme pilot update")
        globex = draft(database, "Slack to #deals: Globex renewal note")
        other = draft(
            database,
            "Slack to #sales: New sales note",
            payload={
                **acme.payload,
                "destination": {**acme.payload["destination"], "label": "#sales"},
            },
        )
        published.request(acme.id)
        client = watch(live)
        changed = approvals.change_waiting(
            database,
            globex.id,
            payload={
                **globex.payload,
                "destination": {**globex.payload["destination"], "label": "#sales"},
            },
            summary="Slack to #sales: Globex renewal note",
        )
        assert changed is not None

        published.update(globex.id)
        invalidated(client, globex.id)

        assert live.get(other.session_id) is None
        assert listed(database, acme.id) == "Post in #deals"
        assert listed(database, other.id) == "Post in #sales: New sales note"
        assert listed(database, globex.id) == ("Post in #sales: Globex renewal note")


def test_set_aside_restore_and_refresh_keep_the_global_scope_current() -> None:
    with closing(db.connect()) as database:
        live, published = publisher(database)
        acme = draft(database, "Slack to #deals: Acme pilot update")
        globex = draft(database, "Slack to #deals: Globex renewal note")
        published.request(acme.id)
        client = watch(live)
        approval_attention.set_aside(database, globex.id, 10)

        published.update(globex.id)
        invalidated(client, globex.id)
        assert listed(database, acme.id) == "Post in #deals"
        approval_attention.back_now(database, globex.id, 3)
        published.refresh()
        invalidated(client)
        assert listed(database, acme.id) == ("Post in #deals: Acme pilot update")


def test_rate_limit_overlay_survives_current_state_publication() -> None:
    with closing(db.connect()) as database:
        live, published = publisher(database)
        card = draft(database, "Slack to #deals: Acme pilot update")
        approvals.start_sending(database, card.id, card.payload, now=2, by="pressed")

        published.update(card.id, retry=CardRateLimited(provider="Slack", retry_at=500))

        shown = events(live, card.session_id)[-1]["card"]
        assert shown["lifecycle"]["rate_limited"] == {"provider": "Slack", "retry_at": 500}
        assert shown["outcome"]["why"] == "Slack is rate limiting."


def test_publication_inside_a_transaction_is_refused_and_rollback_emits_nothing() -> None:
    with closing(db.connect()) as database:
        live, published = publisher(database)
        card = draft(database, "Slack to #deals: Acme pilot update")
        with pytest.raises(RuntimeError), transaction(database):
            published.request(card.id)
        assert events(live, card.session_id) == []


def test_coordinator_reveal_and_hide_refresh_visible_twins_without_settling_reviews() -> None:
    from atlas.api.approval_reveals import ApprovalReveals
    from atlas.store import action_reviews, coordinator_reports, tasks

    with closing(db.connect()) as database:
        live, published = publisher(database)
        acme = draft(database, "Slack to #deals: Acme pilot update")
        globex = draft(database, "Slack to #deals: Globex renewal note")
        task = tasks.begin(
            database,
            session_id=globex.session_id,
            message_id=0,
            instruction="Draft an update",
            trigger="event",
            toolset="proactive",
            owner="fixture",
            now=1,
        )
        action_reviews.bind(database, globex.id, task)
        coordinator_reports.report(database, task.id, "done", 2)
        reveals = ApprovalReveals(database, live)
        reveals.tick(2)
        published.request(acme.id)
        assert listed(database, acme.id) == "Post in #deals"

        client = watch(live)
        coordinator_reports.decide(database, task.id, "show", "", 3)
        reveals.tick(3)
        invalidated(client, globex.id)

        assert listed(database, acme.id) == ("Post in #deals: Acme pilot update")
        assert listed(database, globex.id) == ("Post in #deals: Globex renewal note")
        coordinator_reports.decide(database, task.id, "drop", "", 4)
        reveals.tick(4)
        invalidated(client)
        assert listed(database, acme.id) == "Post in #deals"
        held = approvals.find_card(database, globex.id)
        assert held is not None and held.status == "pending"


@pytest.mark.parametrize("seed_before_publisher", [True, False])
def test_cold_request_preserves_primary_outbox_and_replay(seed_before_publisher: bool) -> None:
    with closing(db.connect()) as database:
        if seed_before_publisher:
            cards = [draft(database, f"Slack to #deals: Cold update {i}") for i in range(260)]
            live, published = publisher(database)
        else:
            live, published = publisher(database)
            cards = [draft(database, f"Slack to #deals: Cold update {i}") for i in range(260)]
        client = Outbox(live.buffers)
        live.connect(client)
        primary = cards[0]

        published.request(primary.id)

        frame = asyncio.run(client.next_frame())
        assert not client.overflowed
        assert frame is not None
        assert primary.id in frame
        invalidated(client)
        session = live.get(primary.session_id)
        assert session is not None
        replay = session.events_since(0)
        assert replay and any(event.type == "approval.request" for event in replay)
        reopened = live.open(primary.session_id).events_since(0)
        assert reopened and any(event.type == "approval.request" for event in reopened)


def test_public_cold_decision_answers_before_updates_without_overflow(rpc: Rpc) -> None:
    with closing(db.connect()) as database:
        cards = [draft(database, f"Slack to #deals: Cold update {i}") for i in range(260)]
    request = rpc.send("approval.decide", {"approval_id": cards[0].id, "decision": "dismiss"})

    first = answer_first(rpc, request)
    assert first["result"]["card"]["status"] == "dismissed"
    heard = rpc.received()
    assert any(
        event["type"] == "approval.update" and event["payload"]["card"]["id"] == cards[0].id
        for event in heard
    )
    assert rpc.call("approval.list")["cards"]


def test_public_cold_visibility_decisions_refresh_changed_peers_after_answer(rpc: Rpc) -> None:
    with closing(db.connect()) as database:
        first = draft(database, "Slack to #deals: Acme pilot update")
        second = draft(database, "Slack to #deals: Globex renewal note")
    for decision in ("not_now", "back_now", "dismiss"):
        request = rpc.send("approval.decide", {"approval_id": second.id, "decision": decision})
        answer_first(rpc, request)
        heard = rpc.received()
        assert any(
            event["type"] == "pages.changed" and "approvals" in event["payload"]["pages"]
            for event in heard
        )
        expected = {card["id"]: card for card in rpc.call("approval.list")["cards"]}
        assert expected[first.id]["row_title"] == (
            "Post in #deals: Acme pilot update" if decision == "back_now" else "Post in #deals"
        )
    assert rpc.call("trail.bring_back", {"card": "approval", "id": second.id})["accepted"]
    heard = rpc.received()
    assert any(
        event["type"] == "pages.changed" and "approvals" in event["payload"]["pages"]
        for event in heard
    )
    expected = {card["id"]: card for card in rpc.call("approval.list")["cards"]}
    assert expected[first.id]["row_title"] == "Post in #deals: Acme pilot update"
    assert expected[second.id]["row_title"] == "Post in #deals: Globex renewal note"


def test_peer_refresh_preserves_failed_review_task_and_execution_authority() -> None:
    from atlas.store import action_reviews, tasks

    with closing(db.connect()) as database:
        primary = draft(database, "Slack to #deals: Primary")
        peer = draft(database, "Slack to #deals: Failed peer")
        task = tasks.begin(
            database,
            session_id=peer.session_id,
            message_id=0,
            instruction="Send the update",
            trigger="event",
            toolset="proactive",
            owner="fixture",
            now=1,
        )
        action_reviews.bind(database, peer.id, task)
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='approval' WHERE id=?", (task.id,)
        )
        approvals.start_sending(database, peer.id, peer.payload, now=2, by="pressed")
        approvals.finish(database, peer.id, status="failed", problem="Provider refused")
        before = database.execute("SELECT * FROM tasks WHERE id=?", (task.id,)).fetchone()
        assert before is not None
        live, published = publisher(database)

        published.request(primary.id)

        after = database.execute("SELECT * FROM tasks WHERE id=?", (task.id,)).fetchone()
        assert after is not None and tuple(after) == tuple(before)
        failed = approvals.find_card(database, peer.id)
        assert failed is not None and failed.status == "failed"
        assert events(live, primary.session_id)


def test_departure_of_large_observed_cohort_keeps_primary_and_changed_peers() -> None:
    with closing(db.connect()) as database:
        cards = [draft(database, "Slack to #deals: Same") for _ in range(260)]
        live, published = publisher(database)
        first = min(cards, key=lambda card: (card.created_at, card.id))
        published.request(first.id)
        before = {
            card.id: (card.row_title, card.row_detail) for card in cards_waiting(database, now=2)
        }
        client = Outbox(live.buffers)
        live.connect(client)
        approvals.dismiss(database, first.id, now=3)
        expected = {card.id: card for card in cards_waiting(database, now=3)}
        changed = {
            card.id
            for card in expected.values()
            if (card.row_title, card.row_detail) != before[card.id]
        }

        published.update(first.id)

        assert not client.overflowed
        invalidated(client, first.id)
        assert changed
        assert {card.id: card for card in cards_waiting(database, now=3)} == expected
        assert all(live.get(card.session_id) is None for card in cards if card.id != first.id)
        session = live.get(first.session_id)
        assert session is not None
        replay = session.events_since(0)
        assert replay and any(event.type == "approval.update" for event in replay)


def test_refresh_burst_coalesces_without_hiding_other_changed_pages() -> None:
    with closing(db.connect()) as database:
        live, published = publisher(database)
        client = watch(live)
        live.tell_every_client(PagesChangedPayload(pages=["documents"]))
        for _ in range(1000):
            published.refresh()

        assert not client.overflowed
        frame = asyncio.run(client.next_frame())
        assert frame is not None
        event = json.loads(frame)["params"]
        assert event["type"] == "pages.changed"
        assert PagesChangedPayload.model_validate(event["payload"]).pages == ["documents"]
        invalidated(client)
