"""Card hardening: atomic superseded redrafts across draft kinds and deterministic connector
idempotency keys."""

import asyncio
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

from atlas.api.one_reply import keep_one_reply
from atlas.approvals import carrying, redrafts
from atlas.approvals.editing_holds import EditingHolds
from atlas.apps_entry import ApiRoute, App
from atlas.card_kinds import CardKind
from atlas.harness import approval_outcomes
from atlas.integrations import api_apps, api_request_identity
from atlas.integrations.errors import ProviderError
from atlas.store import action_reviews, approvals, sessions, tasks
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_outcomes import Outcome, Superseded, card_outcome, endings
from atlas.store.db import connect
from atlas.store.sessions import Message
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import RunContext


class _Desk:
    def __init__(self, database: sqlite3.Connection) -> None:
        self.database = database
        self.editing = EditingHolds(lambda: 10.0)
        self.published_ids: list[str] = []

    def dismiss(self, card_id: str, *, by: None, problem: str | None = None) -> Card | None:
        return approvals.dismiss(self.database, card_id, now=10, by=by, problem=problem)

    def published(self, card: Card) -> None:
        self.published_ids.append(card.id)


def _chat_task(
    database: sqlite3.Connection, session_id: str, prompt: str, now: float
) -> tasks.Task:
    message_id = sessions.add_message(
        database, session_id, Message(role="user", content=prompt), now=now
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=prompt,
        trigger="chat",
        toolset="chat",
        owner="worker-1",
        now=now,
    )


def _draft(
    database: sqlite3.Connection,
    *,
    session_id: str,
    task: tasks.Task,
    call_id: str,
    kind: CardKind,
    payload: JsonObject,
    connection_id: str | None = "conn-1",
    summary: str = "Draft card",
    now: float = 1.0,
) -> Card:
    card = approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id=call_id,
        connection_id=connection_id,
        account="user@acme.com",
        kind=kind,
        payload=payload,
        summary=summary,
        now=now,
    )
    action_reviews.bind(database, card.id, task)
    return card


@pytest.mark.parametrize(
    ("kind", "first_payload", "second_payload", "different_payload"),
    [
        (
            "email.send",
            {"to": ["lee@acme.com"], "subject": "Renewal", "body": "Draft one"},
            {"to": ["lee@acme.com"], "subject": "Renewal", "body": "Draft two"},
            {"to": ["other@acme.com"], "subject": "Renewal", "body": "Draft three"},
        ),
        (
            "slack.send",
            {"destination": {"kind": "channel", "channel_id": "C1"}, "text": "First update"},
            {"destination": {"kind": "channel", "channel_id": "C1"}, "text": "Second update"},
            {"destination": {"kind": "channel", "channel_id": "C2"}, "text": "Other channel"},
        ),
        (
            "slack.send",
            {"channel": "#deals", "text": "First"},
            {"channel": "#deals", "text": "Second"},
            {"channel": "#general", "text": "Third"},
        ),
        (
            "imessage.send",
            {"chat_id": "iMessage;-;+15550001111", "to": "+15550001111", "text": "See you at 2"},
            {"chat_id": "iMessage;-;+15550001111", "to": "+15550001111", "text": "See you at 3"},
            {"chat_id": "iMessage;-;+15550002222", "to": "+15550002222", "text": "Other person"},
        ),
        (
            "imessage.send",
            {"chat_id": None, "to": "+15550001111", "text": "Hi v1"},
            {"chat_id": None, "to": "+15550001111", "text": "Hi v2"},
            {"chat_id": None, "to": "+15550009999", "text": "Hi other"},
        ),
        (
            "calendar.change",
            {
                "action": "update",
                "event_id": "ev-1",
                "title": "Acme sync",
                "start": "2026-10-10T10:00:00Z",
            },
            {
                "action": "update",
                "event_id": "ev-1",
                "title": "Acme sync",
                "start": "2026-10-10T11:00:00Z",
            },
            {
                "action": "update",
                "event_id": "ev-2",
                "title": "Acme sync",
                "start": "2026-10-10T11:00:00Z",
            },
        ),
        (
            "calendar.change",
            {
                "action": "create",
                "event_id": None,
                "title": "  Acme  Demo ",
                "start": "2026-10-10T10:00:00Z",
            },
            {
                "action": "create",
                "event_id": None,
                "title": "acme demo",
                "start": "2026-10-10T11:00:00Z",
            },
            {
                "action": "create",
                "event_id": None,
                "title": "Other meeting",
                "start": "2026-10-10T11:00:00Z",
            },
        ),
        (
            "crm.change",
            {"crm": "HubSpot", "subject": "deal", "crm_id": "deal-42", "stage": "Proposal"},
            {"crm": "HubSpot", "subject": "deal", "crm_id": "deal-42", "stage": "Closed Won"},
            {"crm": "HubSpot", "subject": "deal", "crm_id": "deal-99", "stage": "Closed Won"},
        ),
        (
            "crm.change",
            {"record_id": "rec-7", "note": "Called today"},
            {"record_id": "rec-7", "note": "Called today, agreed on terms"},
            {"record_id": "rec-8", "note": "Called today"},
        ),
        (
            "tool.action",
            {
                "tool": "RunAppAction",
                "arguments": {
                    "app": "pagerduty",
                    "action": "update_incident",
                    "connection": "pd-1",
                    "arguments": {"incident_id": "INC-1", "status": "acknowledged"},
                },
            },
            {
                "tool": "RunAppAction",
                "arguments": {
                    "app": "pagerduty",
                    "action": "update_incident",
                    "connection": "pd-1",
                    "arguments": {"incident_id": "INC-1", "status": "resolved"},
                },
            },
            {
                "tool": "RunAppAction",
                "arguments": {
                    "app": "pagerduty",
                    "action": "update_incident",
                    "connection": "pd-1",
                    "arguments": {"incident_id": "INC-2", "status": "resolved"},
                },
            },
        ),
        (
            "tool.action",
            {"app": "perplexity", "action": "update_monitor", "monitor_id": "mon-5", "query": "v1"},
            {"app": "perplexity", "action": "update_monitor", "monitor_id": "mon-5", "query": "v2"},
            {"app": "perplexity", "action": "update_monitor", "monitor_id": "mon-6", "query": "v2"},
        ),
    ],
)
def test_replaced_by_matches_same_target_and_ignores_other_targets(
    kind: CardKind,
    first_payload: JsonObject,
    second_payload: JsonObject,
    different_payload: JsonObject,
) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=1)
        sessions.create_session(database, "chat-2", source="chat", model="gpt-6-luna", now=1)
        turn1 = _chat_task(database, "chat-1", "Draft first", now=1)
        turn2 = _chat_task(database, "chat-1", "Revise it", now=2)
        other_chat_turn = _chat_task(database, "chat-2", "Other chat", now=1)

        first = _draft(
            database,
            session_id="chat-1",
            task=turn1,
            call_id="c1",
            kind=kind,
            payload=first_payload,
            now=1,
        )
        other_target = _draft(
            database,
            session_id="chat-1",
            task=turn1,
            call_id="c2",
            kind=kind,
            payload=different_payload,
            now=1.5,
        )
        other_session = _draft(
            database,
            session_id="chat-2",
            task=other_chat_turn,
            call_id="c3",
            kind=kind,
            payload=first_payload,
            now=1.6,
        )
        other_connection = _draft(
            database,
            session_id="chat-1",
            task=turn1,
            call_id="c4",
            kind=kind,
            payload=first_payload,
            connection_id="conn-other",
            now=1.7,
        )
        second = _draft(
            database,
            session_id="chat-1",
            task=turn2,
            call_id="c5",
            kind=kind,
            payload=second_payload,
            now=2,
        )

        found = redrafts.replaced_by(database, second, turn2)

        assert [card.id for card in found] == [first.id]
        assert other_target.id not in {card.id for card in found}
        assert other_session.id not in {card.id for card in found}
        assert other_connection.id not in {card.id for card in found}


def test_same_turn_or_unchanged_payload_does_not_supersede() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=1)
        turn1 = _chat_task(database, "chat-1", "Send Slack message", now=1)
        turn2 = _chat_task(database, "chat-1", "Send same Slack message", now=2)

        first = _draft(
            database,
            session_id="chat-1",
            task=turn1,
            call_id="c1",
            kind="slack.send",
            payload={"channel": "#deals", "text": "Hello"},
            now=1,
        )
        same_turn = _draft(
            database,
            session_id="chat-1",
            task=turn1,
            call_id="c2",
            kind="slack.send",
            payload={"channel": "#deals", "text": "Updated in same turn"},
            now=1.5,
        )
        assert redrafts.replaced_by(database, same_turn, turn1) == []
        approvals.dismiss(database, same_turn.id, now=1.6)

        unchanged = _draft(
            database,
            session_id="chat-1",
            task=turn2,
            call_id="c3",
            kind="slack.send",
            payload={"channel": "#deals", "text": "Hello"},
            now=2,
        )
        assert redrafts.replaced_by(database, unchanged, turn2) == []
        assert first.status == "pending"


def test_keep_one_reply_marks_superseded_and_formats_transcript_outcome() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=1)
        turn1 = _chat_task(database, "chat-1", "Draft Slack message", now=1)
        turn2 = _chat_task(database, "chat-1", "Make it shorter", now=2)

        old = _draft(
            database,
            session_id="chat-1",
            task=turn1,
            call_id="c1",
            kind="slack.send",
            payload={
                "destination": {"kind": "channel", "channel_id": "C1"},
                "text": "Long message",
            },
            summary="Slack message to #deals",
            now=1,
        )
        newer = _draft(
            database,
            session_id="chat-1",
            task=turn2,
            call_id="c2",
            kind="slack.send",
            payload={"destination": {"kind": "channel", "channel_id": "C1"}, "text": "Short"},
            summary="Slack message to #deals",
            now=2,
        )
        context = SimpleNamespace(
            database=database,
            session_id="chat-1",
            run_state=RunContext(tool_call_id="c2", task=turn2),
        )
        desk = _Desk(database)

        said = json.loads(
            keep_one_reply(
                cast(Any, desk),
                json.dumps({"approval_id": newer.id, "message": "Proposed."}),
                cast(ToolContext, context),
            )
        )

        reloaded_old = approvals.find_card(database, old.id)
        reloaded_new = approvals.find_card(database, newer.id)
        assert reloaded_old is not None and reloaded_new is not None
        assert reloaded_old.status == "dismissed"
        assert reloaded_new.status == "pending"
        assert reloaded_old.problem == f"Superseded by a newer draft ({newer.id})."
        assert reloaded_old.outcome == {"superseded_by": newer.id}
        assert card_outcome(reloaded_old) == Outcome("superseded", Superseded(newer.id))
        assert endings(database, [reloaded_old]) == {old.id: Superseded(newer.id)}
        assert [each["approval_id"] for each in said["replaced"]] == [old.id]

        [line] = approval_outcomes.outcome_lines(database, [reloaded_old])
        assert line.endswith(
            f": superseded by card {newer.id} (withdrawn; only the newer draft waits)"
        )


def test_keep_one_reply_preserves_user_edited_non_email_draft() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=1)
        turn1 = _chat_task(database, "chat-1", "Draft calendar invite", now=1)
        turn2 = _chat_task(database, "chat-1", "Move it to 3pm", now=2)

        old = _draft(
            database,
            session_id="chat-1",
            task=turn1,
            call_id="c1",
            kind="calendar.change",
            payload={"action": "update", "event_id": "ev-1", "title": "Sync", "start": "10:00"},
            summary="Update Sync",
            now=1,
        )
        approvals.revise(database, old.id, {**old.payload, "title": "User Edited Sync"})
        newer = _draft(
            database,
            session_id="chat-1",
            task=turn2,
            call_id="c2",
            kind="calendar.change",
            payload={"action": "update", "event_id": "ev-1", "title": "Sync", "start": "15:00"},
            summary="Update Sync",
            now=2,
        )
        context = SimpleNamespace(
            database=database,
            session_id="chat-1",
            run_state=RunContext(tool_call_id="c2", task=turn2),
        )

        said = json.loads(
            keep_one_reply(
                cast(Any, _Desk(database)),
                json.dumps({"approval_id": newer.id, "message": "Proposed."}),
                cast(ToolContext, context),
            )
        )

        reloaded_old = approvals.find_card(database, old.id)
        reloaded_new = approvals.find_card(database, newer.id)
        assert reloaded_old is not None and reloaded_new is not None
        assert reloaded_old.status == "pending"
        assert reloaded_new.status == "dismissed"
        assert "error" in said


@pytest.mark.no_database
def test_idempotency_key_for_is_deterministic() -> None:
    assert carrying.idempotency_key_for("card-abc") == "atlas-card-card-abc"
    assert carrying.idempotency_key_for("card-abc") == carrying.idempotency_key_for("card-abc")
    assert carrying.idempotency_key_for("card-abc") != carrying.idempotency_key_for("card-xyz")


def _fake_api_app(
    *,
    idempotent_actions: tuple[str, ...] = (),
    idempotency_header: str | None = None,
) -> App:
    return App(
        id="test_idemp_app",
        name="Test Pay",
        what="Test payment connector",
        shelf="finance",
        route=ApiRoute(
            base="https://api.testpay.example",
            hosts=("api.testpay.example",),
            idempotent_actions=idempotent_actions,
            idempotency_header=idempotency_header,
        ),
        connects_by="key",
        reads="payments",
        may_change="payments",
        who_signed_in=None,
    )


@pytest.mark.no_database
def test_api_apps_retries_send_identical_deterministic_idempotency_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"id": "pay_1"})

    catalogue: tuple[JsonObject, ...] = (
        {
            "id": "create_payment",
            "method": "POST",
            "path": "/v1/payments",
            "about": "Create payment",
            "parameters": {},
            "body": {"amount": "integer: Amount in cents"},
            "reads": False,
        },
        {
            "id": "get_payment",
            "method": "GET",
            "path": "/v1/payments",
            "about": "List payments",
            "parameters": {},
            "reads": True,
        },
    )

    def load(_app_id: str) -> tuple[JsonObject, ...]:
        return catalogue

    monkeypatch.setattr(api_apps, "_catalogue", load)
    app = _fake_api_app()
    key = carrying.idempotency_key_for("card-42")

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            await api_apps.run(
                app, http, "tok", "create_payment", {"amount": 500}, idempotency_key=key
            )
            await api_apps.run(
                app, http, "tok", "create_payment", {"amount": 500}, idempotency_key=key
            )
            await api_apps.run(app, http, "tok", "get_payment", {}, idempotency_key=key)

    asyncio.run(exercise())

    assert len(captured) == 3
    assert captured[0].headers["Idempotency-Key"] == "atlas-card-card-42"
    assert captured[1].headers["Idempotency-Key"] == "atlas-card-card-42"
    assert "Idempotency-Key" not in captured[2].headers


@pytest.mark.no_database
def test_api_apps_route_idempotency_header_uses_exact_call_across_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"ok": True})

    catalogue: tuple[JsonObject, ...] = (
        {
            "id": "create_charge",
            "method": "POST",
            "path": "/v1/charges",
            "about": "Create charge",
            "parameters": {},
            "body": {"amount": "integer: Amount"},
            "reads": False,
        },
    )

    def load(_app_id: str) -> tuple[JsonObject, ...]:
        return catalogue

    monkeypatch.setattr(api_apps, "_catalogue", load)
    opt_in_app = _fake_api_app(idempotency_header="X-Idempotency-Key")
    strict_app = _fake_api_app(idempotent_actions=("create_charge",))

    async def exercise() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            with api_request_identity.exact_call("card-77", "conn-1"):
                await api_apps.run(opt_in_app, http, "tok", "create_charge", {"amount": 100})
                await api_apps.run(opt_in_app, http, "tok", "create_charge", {"amount": 100})
            with pytest.raises(ProviderError):
                await api_apps.run(strict_app, http, "tok", "create_charge", {"amount": 100})

    asyncio.run(exercise())

    assert len(captured) == 2
    assert captured[0].headers["X-Idempotency-Key"] == captured[1].headers["X-Idempotency-Key"]
    assert captured[0].headers["X-Idempotency-Key"].startswith("atlas-")
