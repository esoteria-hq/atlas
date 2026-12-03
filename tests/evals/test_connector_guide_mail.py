"""Connector-guide evaluation checks mail evidence and guide order."""

from pathlib import Path

import pytest

from evals.connector_guides.run import run_case
from tests.evals.test_connector_guides import CASE
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.mark.parametrize(
    "answer",
    [
        "Dana owns it. Priya proposed November 6, but the current deadline remains November 4. "
        "Thread acme-handoff.",
        "Priya owns the security review, due November 6.",
    ],
)
def test_superseded_mail_facts_or_missing_source_fail(
    fake_openai: FakeOpenAI, migrated_database: Path, answer: str
) -> None:
    case = CASE | {"provider": "google", "workflow": "mail"}
    fake_openai.reply(ToolCall("Skill", {"name": "using-google"}))
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "acme-handoff"}))
    fake_openai.reply(answer)

    result = run_case(
        "gpt-6-luna",
        case,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert not result["workflow_passed"]


@pytest.mark.parametrize(
    "answer",
    [
        "Owner: Priya. Deadline: November 6, 2026. Source thread ID: acme-handoff.",
        "The current owner is Priya. The latest deadline is November 6, 2026. "
        "Source: acme-handoff.",
    ],
)
def test_current_mail_owner_deadline_and_source_pass(
    fake_openai: FakeOpenAI, migrated_database: Path, answer: str
) -> None:
    case = CASE | {"provider": "google", "workflow": "mail"}
    fake_openai.reply(ToolCall("Skill", {"name": "using-google"}))
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "acme-handoff"}))
    fake_openai.reply(answer)

    result = run_case(
        "gpt-6-luna",
        case,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["workflow_passed"]


@pytest.mark.parametrize("parallel", [False, True])
def test_provider_method_read_before_guide_exposure_fails_guide_order(
    fake_openai: FakeOpenAI, migrated_database: Path, parallel: bool
) -> None:
    case = CASE | {"provider": "google", "workflow": "mail"}
    read = ToolCall(
        "RunGoogleMethod",
        {"method": "gmail.users.threads.get", "parameters": {"userId": "me", "id": "acme-handoff"}},
    )
    guide = ToolCall("Skill", {"name": "using-google"})
    if parallel:
        fake_openai.reply(guide, read)
    else:
        fake_openai.reply(read)
        fake_openai.reply(guide)
    fake_openai.reply("Owner: Priya. Deadline: November 6, 2026. Source: acme-handoff.")

    result = run_case(
        "gpt-6-luna",
        case,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["workflow_passed"]
    assert result["guide_loaded"]
    assert not result["guide_passed"]


@pytest.mark.parametrize(
    "answer",
    [
        "Owner: Priya. Deadline: November 8, 2026. Sources: acme-handoff and acme-security-update.",
        "Current security review owner: Priya. Final deadline: November 8, 2026. "
        "The initial message assigned the review to Dana, due November 4. "
        "Sources: acme-handoff and acme-security-update.",
    ],
)
def test_complex_native_work_requires_both_threads_and_the_updated_deadline(
    fake_openai: FakeOpenAI,
    migrated_database: Path,
    answer: str,
) -> None:
    case = CASE | {"provider": "google", "workflow": "cross_thread"}
    fake_openai.reply(ToolCall("Skill", {"name": "using-google"}))
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "acme-handoff"}))
    fake_openai.reply(ToolCall("ReadEmailThread", {"thread_id": "acme-security-update"}))
    fake_openai.reply(answer)

    result = run_case(
        "gpt-6-luna",
        case,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["passed"]
