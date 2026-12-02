"""A pass-loop restart preserves pending card announcements on still-connected sockets."""

import asyncio
import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import engine_work
from atlas.store import coordinator_reports
from tests.api.atlas_card_results import RESULT, settled
from tests.api.google_accounts import connect_google
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import routine_run
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until


@pytest.fixture
def app_options(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    shown = asyncio.Event()
    decide = coordinator_reports.decide
    recover = engine_work.run_passes
    first = True

    def decided(
        database: sqlite3.Connection,
        task_id: str,
        decision: coordinator_reports.Decision,
        reason: str,
        now: float,
    ) -> None:
        decide(database, task_id, decision, reason, now)
        if decision == "show":
            shown.set()

    async def restart_after_show(*args: Any, **kwargs: Any) -> None:
        nonlocal first
        if not first:
            await recover(*args, **kwargs)
            return
        first = False
        running = asyncio.create_task(recover(*args, **kwargs))
        try:
            await shown.wait()
        finally:
            running.cancel()
            await asyncio.gather(running, return_exceptions=True)
        raise RuntimeError("Recovery failed after the decision, before the next announcement pass.")

    monkeypatch.setattr(coordinator_reports, "decide", decided)
    monkeypatch.setattr(engine_work, "run_passes", restart_after_show)
    return {"run_briefs": False}


def test_a_recovery_restart_still_announces_a_revealed_approval_to_the_connected_client(
    client: TestClient,
    browser: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": "rep@acme.com",
                "to": ["priya@acme.com"],
                "subject": "Pilot",
                "body": "Hi.",
            },
        )
    )
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "intent": "prepared_action"}))
    settled(rpc, routine_run(rpc))
    [card] = rpc.call("approval.list")["cards"]
    heard: list[Json] = []

    def announced() -> bool:
        heard.extend(rpc.received())
        return any(
            event["type"] == "approval.update" and event["payload"]["card"]["id"] == card["id"]
            for event in heard
        )

    until(announced)
    [recovery] = [
        loop for loop in client.get("/health").json()["loops"] if loop["name"] == "task_recovery"
    ]
    assert recovery["restarts"] == 1
