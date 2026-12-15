"""User-facing coding job card and work errors strip internal model directives while preserving
the raw LLM-facing error on `Result.error`."""

from __future__ import annotations

import asyncio
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing
from types import SimpleNamespace
from typing import Any, cast

import pytest

from atlas.api import coding_job_cards
from atlas.api.contracts.coding_jobs import CodingJobWorkParams
from atlas.api.ws import RpcConnection
from atlas.coding_agent_kinds import Place
from atlas.coding_job_results import Result, from_the_mac, user_error
from atlas.devices.devices import Devices
from atlas.integrations.cloud_computer_coding import CodingJobReceipt
from atlas.integrations.coding_agents import UsersCodingAgent
from atlas.store import coding_jobs, sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message

CONFIG_ERROR = re.compile(
    r"not installed|isn't installed|api key|sign[- ]?in|not configured",
    re.IGNORECASE,
)
FORBIDDEN_MODEL_COPY = (
    "Tell the user",
    "with agent atlas",
    "where: cloud_computer",
    "RequestSecret",
    "the user's",
    "CodingAgent action",
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _record_failed_job(
    database: sqlite3.Connection,
    *,
    agent: str,
    place: Place,
    result: Result,
) -> coding_jobs.Job:
    job_id = f"job-{uuid.uuid4().hex[:16]}"
    now = 1_700_000_000.0
    session_id = f"chat-{job_id}"
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=now)
    message_id = sessions.add_message(
        database, session_id, Message(role="user", content="Fix the bug"), now=now
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Fix the bug",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=now,
    )
    job = coding_jobs.Job(
        job_id=job_id,
        task_id=task.id,
        agent=agent,
        place=place,
        repo="acme/app",
        title="Repair OAuth token refresh",
        work_branch="fix/oauth-refresh",
        started_at=now,
        result=None,
        device_id="dev-mac" if place == "mac" else None,
        platform="macos" if place == "mac" else None,
    )
    coding_jobs.started(database, job, give_up_at=now + 3600)
    coding_jobs.heard(database, job_id, result, now=now + 1)
    stored = coding_jobs.find(database, job_id)
    assert stored is not None
    return stored


def _fake_connection(database: sqlite3.Connection) -> RpcConnection:
    return cast(
        RpcConnection,
        SimpleNamespace(
            database=database,
            devices=Devices(database),
            accounts=SimpleNamespace(cloud_computer=None),
        ),
    )


def _assert_clean_user_copy(text: str) -> None:
    for forbidden in FORBIDDEN_MODEL_COPY:
        assert forbidden not in text, f"Leaked model copy {forbidden!r} in {text!r}"


@pytest.mark.parametrize("cloud_computer", [False, True])
def test_from_the_mac_not_signed_in_strips_model_copy_on_card_and_work(
    database: sqlite3.Connection, cloud_computer: bool
) -> None:
    raw_detail = "Your sign-in expired (HTTP 401)."
    result = from_the_mac(
        "pi",
        {"state": "failed", "trouble": "not_signed_in", "error": raw_detail},
        cloud_computer=cloud_computer,
    )
    assert result.error is not None
    assert "Tell the user so plainly" in result.error
    assert "with agent atlas" in result.error
    if cloud_computer:
        assert "where: cloud_computer" in result.error

    job = _record_failed_job(
        database,
        agent="pi",
        place="mac",
        result=result,
    )
    expected = (
        "Pi isn't signed in on your Mac (sign in once there by running `pi` in Terminal). "
        "Your sign-in expired (HTTP 401)."
    )

    card = coding_job_cards.view(f"chat-{job.job_id}", job, database)
    assert card.error is not None
    assert card.error == expected
    assert raw_detail in card.error
    _assert_clean_user_copy(card.error)
    assert CONFIG_ERROR.search(card.error) is not None

    work = asyncio.run(
        coding_job_cards.work(_fake_connection(database), CodingJobWorkParams(job_id=job.job_id))
    )
    assert work.card.error == expected
    assert work.summary is not None
    assert work.summary == expected
    assert raw_detail in work.summary
    _assert_clean_user_copy(work.summary)


@pytest.mark.parametrize("cloud_computer", [False, True])
@pytest.mark.parametrize(
    ("agent", "trouble", "raw_error", "expected"),
    [
        (
            "codex",
            "not_installed",
            None,
            "Codex isn't installed on your Mac.",
        ),
        (
            "pi",
            "not_signed_in",
            None,
            "Pi isn't signed in on your Mac (sign in once there by running `pi` in Terminal).",
        ),
        (
            "claude_code",
            "bad_key",
            "401 invalid x-api-key",
            (
                "Claude Code's API key was refused on your Mac (check the key in your shell). "
                "401 invalid x-api-key"
            ),
        ),
    ],
)
def test_from_the_mac_troubles_emit_second_person_config_copy(
    database: sqlite3.Connection,
    cloud_computer: bool,
    agent: str,
    trouble: str,
    raw_error: str | None,
    expected: str,
) -> None:
    result = from_the_mac(
        agent,
        {"state": "failed", "trouble": trouble, "error": raw_error},
        cloud_computer=cloud_computer,
    )
    assert result.error is not None
    assert "Tell the user so plainly" in result.error

    job = _record_failed_job(
        database,
        agent=agent,
        place="mac",
        result=result,
    )
    card = coding_job_cards.view(f"chat-{job.job_id}", job, database)
    assert card.error is not None
    assert card.error == expected
    _assert_clean_user_copy(card.error)
    assert CONFIG_ERROR.search(card.error) is not None

    work = asyncio.run(
        coding_job_cards.work(_fake_connection(database), CodingJobWorkParams(job_id=job.job_id))
    )
    assert work.summary is not None
    assert work.summary == expected
    _assert_clean_user_copy(work.summary)


@pytest.mark.parametrize(
    ("agent", "trouble", "raw_error", "expected"),
    [
        (
            "claude_code",
            "not_signed_in",
            "Missing API key",
            (
                "Claude Code isn't signed in on the cloud computer: your Claude API key "
                "(ANTHROPIC_API_KEY) didn't reach it. Missing API key"
            ),
        ),
        (
            "claude_code",
            "bad_key",
            "401 authentication_error",
            (
                "Anthropic refused your Claude API key, so Claude Code couldn't work. "
                "401 authentication_error"
            ),
        ),
        (
            "codex",
            "not_signed_in",
            "Token expired",
            (
                "Codex isn't signed in on the cloud computer (or OpenAI refused its sign-in "
                "there), and no OpenAI API key (OPENAI_API_KEY) reached it. Token expired"
            ),
        ),
        (
            "codex",
            "bad_key",
            None,
            "OpenAI refused your OpenAI API key, so Codex couldn't work.",
        ),
        (
            "pi",
            "not_installed",
            None,
            "Pi isn't installed on the cloud computer.",
        ),
        (
            "acp:goose",
            "bad_key",
            "invalid token",
            (
                "The model provider refused the ACP coding harness's API key on the cloud "
                "computer. invalid token"
            ),
        ),
    ],
)
def test_cloud_computer_troubles_strip_offer_and_request_secret_directives(
    agent: str, trouble: str, raw_error: str | None, expected: str
) -> None:
    driver = UsersCodingAgent(cast(Any, None), agent, {})
    receipt = CodingJobReceipt(
        job_id="job-cloud-1",
        state="failed",
        branch="fix/auth",
        commits=(),
        summary="",
        error=raw_error,
        started_at=1_700_000_000.0,
        ended_at=1_700_000_010.0,
        trouble=trouble,
    )
    result = driver.result(receipt)
    assert result.error is not None
    assert "Tell the user so plainly" in result.error

    cleaned = user_error(result.error)
    assert cleaned == expected
    _assert_clean_user_copy(cleaned)
    assert CONFIG_ERROR.search(cleaned) is not None


def test_ordinary_error_passes_through_unchanged(database: sqlite3.Connection) -> None:
    ordinary = "Tests failed in src/auth.py: expected 200 for the user's session, got 500."
    assert user_error(ordinary) == ordinary

    job = _record_failed_job(
        database,
        agent="pi",
        place="mac",
        result=Result(state="failed", error=ordinary),
    )
    card = coding_job_cards.view(f"chat-{job.job_id}", job, database)
    assert card.error == ordinary

    work = asyncio.run(
        coding_job_cards.work(_fake_connection(database), CodingJobWorkParams(job_id=job.job_id))
    )
    assert work.summary == ordinary
