"""Regression tests for AutomationBench runner WebSocket reconnect and transient retry."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from starlette.websockets import WebSocketDisconnect

from atlas import bringing, paths
from atlas.api import financial
from atlas.api.app import create_app as real_create_app
from atlas.api.event_buffers import EventBuffers
from atlas.store.db import connect
from evals.automationbench.run import run_with_retries
from evals.automationbench.run_task import Outcome, run_task
from evals.automationbench.world import Asked, Task
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]

USER = "agent@company.example.com"
JORDANS_EMAIL: Json = {
    "id": "msg_3001",
    "thread_id": "thr_3001",
    "from": "jordan.lee@acmecorp.example.com",
    "from_name": "Jordan Lee",
    "to": [USER],
    "cc": [],
    "subject": "Updated phone number",
    "body_plain": "My new direct line is +1-555-0101.",
    "label_ids": ["INBOX"],
    "internal_date": 1771578000000,
    "is_read": False,
}


class _StandInWorld:
    def __init__(self) -> None:
        self.asked: list[Asked] = []

    def fetch(self, asked: Asked) -> str:
        self.asked.append(asked)
        if asked.url.endswith("/threads"):
            return json.dumps({"threads": [{"id": "thr_3001", "historyId": "1"}]})
        if asked.url.endswith("/threads/thr_3001"):
            return json.dumps({"id": "thr_3001", "messages": [JORDANS_EMAIL]})
        if asked.url.endswith("/messages/send"):
            return json.dumps({"id": "sent_1", "threadId": "thr_3001", "labelIds": ["SENT"]})
        return json.dumps({})

    def score(self) -> Json:
        sent = any(a.url.endswith("/messages/send") for a in self.asked)
        check = {"type": "gmail_message_sent", "passed": sent, "excluded": False}
        return {"partial_credit": float(sent), "passed": sent, "assertions": [check]}


class _DisconnectFirstSocket:
    """ASGI wrapper that stalls the first WebSocket connection after `prompt.submit` succeeds so
    Atlas's real Outbox overflows during `_drive()` and closes with `_TOO_FAR_BEHIND = 1013`."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self.ws_connections = 0
        self.closed_codes: list[int] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "websocket":
            await self._app(scope, receive, send)
            return
        self.ws_connections += 1
        conn_index = self.ws_connections
        prompt_accepted = False
        stalled_once = False

        async def wrapped_send(message: Message) -> None:
            nonlocal prompt_accepted, stalled_once
            text = str(message.get("text", ""))
            if message["type"] == "websocket.close":
                self.closed_codes.append(int(message.get("code", 1000)))
            elif (
                conn_index == 1
                and message["type"] == "websocket.send"
                and '"status":"streaming"' in text
            ):
                prompt_accepted = True
            elif (
                conn_index == 1
                and prompt_accepted
                and not stalled_once
                and message["type"] == "websocket.send"
                and '"method":"event"' in text
            ):
                stalled_once = True
                await asyncio.sleep(0.25)
            await send(message)

        await self._app(scope, receive, wrapped_send)


def _sample_task() -> Task:
    return Task(
        "simple",
        3001,
        "simple.email_reply",
        "Do not ask clarifying questions.",
        "Thank Jordan for the new number.",
        datetime(2026, 2, 20, 10, tzinfo=ZoneInfo("America/New_York")),
        ["gmail"],
        USER,
    )


def test_run_task_reconnects_and_replays_after_1013_too_far_behind(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "phone"}, call_id="c0"))
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["jordan.lee@acmecorp.example.com"], "subject": "Thanks", "body": "Got it."},
            call_id="c1",
        )
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "Ready to send Jordan a thank-you."}))
    fake_openai.reply("Ready to send Jordan a thank-you.")
    fake_openai.reply(ToolCall("SendToUser", {"content": "Sent Jordan a thank-you."}))
    fake_openai.reply("Sent Jordan a thank-you.")

    wrappers: list[_DisconnectFirstSocket] = []

    def create_small_outbox_app(*args: Any, **kwargs: Any) -> Any:
        kwargs["event_buffers"] = EventBuffers(outbox_events=1, replay_events=64)
        wrapper = _DisconnectFirstSocket(real_create_app(*args, **kwargs))
        wrappers.append(wrapper)
        return wrapper

    monkeypatch.setattr("atlas.api.app.create_app", create_small_outbox_app)

    world = _StandInWorld()
    outcome = run_task(
        world,
        _sample_task(),
        model="gpt-6-luna",
        openai=fake_openai.client(),
        with_rules=False,
        limit_seconds=30,
        look_every=0.01,
        quiet_looks=3,
    )

    assert outcome.score["passed"] is True
    assert outcome.infra_error is None
    assert [card["kind"] for card in outcome.cards] == ["email.send"]
    assert any("Sent Jordan a thank-you." in ans for ans in outcome.answers)
    assert wrappers[0].ws_connections >= 2
    assert 1013 in wrappers[0].closed_codes


def test_run_task_recovers_answers_and_card_status_when_replay_is_truncated(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "phone"}, call_id="c0"))
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["jordan.lee@acmecorp.example.com"], "subject": "Thanks", "body": "Got it."},
            call_id="c1",
        )
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "Ready to send Jordan a thank-you."}))
    fake_openai.reply("Ready to send Jordan a thank-you.")
    fake_openai.reply(ToolCall("SendToUser", {"content": "Sent Jordan a thank-you."}))
    fake_openai.reply("Sent Jordan a thank-you.")

    wrappers: list[_DisconnectFirstSocket] = []

    def create_tiny_replay_app(*args: Any, **kwargs: Any) -> Any:
        kwargs["event_buffers"] = EventBuffers(outbox_events=1, replay_events=1)
        wrapper = _DisconnectFirstSocket(real_create_app(*args, **kwargs))
        wrappers.append(wrapper)
        return wrapper

    monkeypatch.setattr("atlas.api.app.create_app", create_tiny_replay_app)

    world = _StandInWorld()
    outcome = run_task(
        world,
        _sample_task(),
        model="gpt-6-luna",
        openai=fake_openai.client(),
        with_rules=False,
        limit_seconds=30,
        look_every=0.01,
        quiet_looks=3,
    )

    assert outcome.score["passed"] is True
    assert outcome.infra_error is None
    assert [card["kind"] for card in outcome.cards] == ["email.send"]
    assert any("Sent Jordan a thank-you." in ans for ans in outcome.answers)
    assert wrappers[0].ws_connections >= 2
    assert 1013 in wrappers[0].closed_codes


def test_run_with_retries_treats_websocket_disconnect_as_transient() -> None:
    bare = Outcome(
        {"passed": True, "partial_credit": 1.0, "assertions": []}, "completed", None, 1.0
    )
    attempts = {"n": 0}

    def flaky_ws() -> tuple[str, Outcome, int]:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise WebSocketDisconnect(code=1013)
        return "req", bare, 0

    req, recovered, blocked = run_with_retries(flaky_ws, retries=1)
    assert (attempts["n"], req, recovered.score["passed"], recovered.infra_error, blocked) == (
        2,
        "req",
        True,
        None,
        0,
    )

    def always_drops() -> tuple[str, Outcome, int]:
        raise WebSocketDisconnect(code=1013)

    _, failed, _ = run_with_retries(always_drops, retries=1)
    assert failed.score["passed"] is False
    assert failed.infra_error is not None and "WebSocketDisconnect" in failed.infra_error


def test_run_task_disables_card_valuation(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "phone"}, call_id="c0"))
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["jordan.lee@acmecorp.example.com"], "subject": "Thanks", "body": "Got it."},
            call_id="c1",
        )
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "Ready to send Jordan a thank-you."}))
    fake_openai.reply("Ready to send Jordan a thank-you.")
    fake_openai.reply(ToolCall("SendToUser", {"content": "Sent Jordan a thank-you."}))
    fake_openai.reply("Sent Jordan a thank-you.")

    observed: dict[str, Any] = {}

    def spy_create_app(*args: Any, **kwargs: Any) -> Any:
        app = real_create_app(*args, **kwargs)
        observed["config_text"] = paths.config_file().read_text()
        observed["choice"] = bringing.card_valuation_choice()
        with closing(connect()) as database:
            observed["valuation_enabled"] = financial.valuation_enabled(database)
        return app

    monkeypatch.setattr("atlas.api.app.create_app", spy_create_app)

    trace_path = tmp_path / "trace.json"
    world = _StandInWorld()
    outcome = run_task(
        world,
        _sample_task(),
        model="gpt-6-luna",
        openai=fake_openai.client(),
        with_rules=False,
        limit_seconds=30,
        look_every=0.01,
        quiet_looks=3,
        trace_out=trace_path,
    )

    assert outcome.score["passed"] is True
    assert [card["kind"] for card in outcome.cards] == ["email.send"]
    assert observed["valuation_enabled"] is False
    assert observed["choice"] is False
    assert "card_valuation: false" in observed["config_text"]
    exported = json.loads(trace_path.read_text())
    financial_runs = [
        run for run in exported["atlas_traces"]["runs"] if run.get("toolset") == "financial"
    ]
    assert financial_runs == []


def test_run_task_restores_atlas_home_and_vault_key(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    original_home = str(tmp_path / "kept-home")
    original_vault = "original-vault-key"
    monkeypatch.setenv("ATLAS_HOME", original_home)
    monkeypatch.setenv("ATLAS_VAULT_KEY", original_vault)
    fake_openai.reply("Done.")

    task = Task(
        "simple",
        3002,
        "simple.env_restore",
        "Do not ask clarifying questions.",
        "Say done.",
        datetime(2026, 2, 20, 10, tzinfo=ZoneInfo("America/New_York")),
        [],
        USER,
    )

    run_task(
        _StandInWorld(),
        task,
        model="gpt-6-luna",
        openai=fake_openai.client(),
        with_rules=False,
        limit_seconds=30,
        look_every=0.01,
        quiet_looks=1,
    )

    assert os.environ.get("ATLAS_HOME") == original_home
    assert os.environ.get("ATLAS_VAULT_KEY") == original_vault
