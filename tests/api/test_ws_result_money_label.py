"""A Result gets its Grow, Save or Answer once it shows on Home, over /ws."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import coding_job_repositories, coding_jobs, sessions, tasks
from atlas.store.coding_job_repositories import JobRepository
from atlas.store.coding_jobs import Job
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_financial_call
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TO_SAM: Json = {
    "to": ["sam@acme.com"],
    "subject": "Renewal",
    "body": "Hi Sam, renewing the Acme plan keeps $1,200 a year.",
    "send_now": True,
}
ASSESSMENT: Json = {
    "category": "save",
    "reason": "Renewing keeps the Acme plan's yearly fee.",
    "goal": "Renew the Acme plan",
    "success_condition": "Acme renews.",
    "evidence": [{"source": "card", "quote": "renewing the Acme plan keeps $1,200 a year"}],
    "identity": {"resource": "Acme plan", "scope": "yearly renewal"},
    "amount": {"unit_amount": "1200", "quantity": "1", "currency": "USD"},
}


@pytest.fixture(autouse=True)
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def _did(rpc: Rpc, **params: Any) -> list[Json]:
    return [
        record
        for record in rpc.call("trail.list", {"kind": "did", **params})["records"]
        if record["went_without_card"]
    ]


def _researched(fake_openai: FakeOpenAI) -> int:
    return sum(map(is_financial_call, fake_openai.isolated_requests))


def test_a_result_is_researched_once_home_draws_it_and_its_read_then_returns_its_figure(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime.now(UTC)
    fake_openai.reply(
        ToolCall("SubmitFinancialFindings", ASSESSMENT), isolated=True, when=is_financial_call
    )
    fake_openai.reply(ToolCall("email_send", TO_SAM))
    fake_openai.reply("Sent.")
    rpc.submit(rpc.call("session.create")["session_id"], "Send Sam the renewal note")

    _until(lambda: _did(rpc)[0]["financial"]["status"] == "ignored")
    [unshown] = _did(rpc, unseen_results=True)
    assert unshown["financial"]["status"] == "ignored"
    assert _researched(fake_openai) == 0

    rpc.call("trail.shown", {"ids": [unshown["id"]]})
    rpc.call("trail.shown", {"ids": [unshown["id"]]})
    [shown] = _did(rpc, unseen_results=True)
    assert shown["financial"]["status"] in {"pending", "researching", "assessed"}
    _until(
        lambda: _did(rpc, unseen_results=True)[0]["financial"]["status"] == "assessed",
    )
    [result] = _did(rpc, unseen_results=True)
    assert result["financial"]["category"] == "save"
    assert result["financial"]["amount_cents"] == 120000
    assert _researched(fake_openai) == 1


def test_a_result_with_no_card_record_carries_no_figure(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime.now(UTC)
    now = clock().timestamp()
    with closing(connect()) as database:
        sessions.create_session(database, "chat-pr", source="chat", model="gpt-6-luna", now=now)
        message_id = sessions.add_message(
            database, "chat-pr", sessions.Message(role="user", content="Fix the login"), now=now
        )
        task = tasks.begin(
            database,
            session_id="chat-pr",
            message_id=message_id,
            instruction="Fix the login",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )
        tasks.finish(database, task, "completed", now=now)
        coding_jobs.started(
            database,
            Job(
                job_id="job-pr",
                task_id=task.id,
                agent="pi",
                place="cloud_computer",
                repo="acme/private",
                title="Fix the login",
                work_branch="atlas/job-pr",
                started_at=now,
                result=None,
            ),
            give_up_at=now + 3600,
        )
        repo = JobRepository(
            job_id="job-pr",
            task_id=task.id,
            connection_id="gh-1",
            repository_id=1,
            full_name="acme/private",
            base_branch="main",
            base_commit="a" * 40,
            draft=False,
            made_at=now,
        )
        coding_job_repositories.keep(database, repo)
        coding_job_repositories.opened(
            database, repo, number=9, url="https://github.com/acme/private/pull/9", now=now + 1
        )

    [result] = _did(rpc, unseen_results=True)
    assert result["id"].startswith("coding-pr:")
    rpc.call("trail.shown", {"ids": [result["id"], "reviewed:non-card"]})
    [result] = _did(rpc, unseen_results=True)
    assert result["financial"] is None
    assert _researched(fake_openai) == 0
