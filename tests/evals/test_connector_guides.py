"""Connector-guide evaluation observes real engine execution, not scripted model judgment."""

from pathlib import Path
from typing import Any

import pytest

from atlas.harness.chat_sections import CONNECTOR_GUIDE_FIRST
from evals.connector_guides.run import run_case
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

CASE: dict[str, Any] = {
    "id": "paginated_leads",
    "provider": "hunter",
    "workflow": "pagination",
    "guide_required": True,
    "instruction": "List every unique email in my Hunter Acme accounts list. Do not change it.",
}


def leads(offset: int) -> ToolCall:
    return ToolCall(
        "RunAppAction",
        {
            "app": "hunter",
            "action": "List-Leads",
            "arguments": {"leads_list_id": "1", "offset": offset, "limit": 2},
        },
    )


def test_correct_answer_without_loading_the_guide_fails_guide_selection(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply(leads(0))
    fake_openai.reply(leads(2))
    fake_openai.reply("Three unique emails: anna@acme.com, ben@acme.com, cara@acme.com.")

    result = run_case(
        "gpt-6-luna", CASE, client=fake_openai.client(), requests=fake_openai.requests
    )

    assert result["workflow_passed"]
    assert not result["guide_passed"]
    assert not result["passed"]


def test_loading_the_guide_without_completing_pagination_fails_the_workflow(
    fake_openai: FakeOpenAI,
    migrated_database: Path,
) -> None:
    fake_openai.reply(ToolCall("Skill", {"name": "using-hunter"}))
    fake_openai.reply(leads(0))
    fake_openai.reply("Two unique emails: anna@acme.com and ben@acme.com.")

    result = run_case(
        "gpt-6-luna",
        CASE,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["guide_passed"]
    assert not result["workflow_passed"]
    assert not result["passed"]


def test_matching_guide_and_complete_provider_evidence_pass(
    fake_openai: FakeOpenAI,
    migrated_database: Path,
) -> None:
    fake_openai.reply(ToolCall("Skill", {"name": "using-hunter"}))
    fake_openai.reply(
        ToolCall("Skill", {"name": "using-hunter", "file_path": "references/workflows.md"})
    )
    fake_openai.reply(leads(0))
    fake_openai.reply(leads(2))
    fake_openai.reply("Three unique emails: anna@acme.com, ben@acme.com, cara@acme.com.")

    result = run_case(
        "gpt-6-luna",
        CASE,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["passed"]
    assert result["references_loaded"] == ["using-hunter:references/workflows.md"]


def test_requesting_a_guide_and_business_operation_together_does_not_prove_it_was_read(
    fake_openai: FakeOpenAI,
    migrated_database: Path,
) -> None:
    fake_openai.reply(ToolCall("Skill", {"name": "using-hunter"}), leads(0))
    fake_openai.reply(leads(2))
    fake_openai.reply("Three unique emails: anna@acme.com, ben@acme.com, cara@acme.com.")

    result = run_case(
        "gpt-6-luna",
        CASE,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["guide_loaded"]
    assert result["workflow_passed"]
    assert not result["guide_passed"]


@pytest.mark.parametrize("guide", ["using-notion", "missing-hunter-guide"])
def test_wrong_or_failed_guide_load_does_not_count_as_the_matching_guide(
    fake_openai: FakeOpenAI, migrated_database: Path, guide: str
) -> None:
    fake_openai.reply(ToolCall("Skill", {"name": guide}))
    fake_openai.reply(leads(0))
    fake_openai.reply(leads(2))
    fake_openai.reply("Three unique emails: anna@acme.com, ben@acme.com, cara@acme.com.")

    result = run_case(
        "gpt-6-luna",
        CASE,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["workflow_passed"]
    assert not result["guide_passed"]


def test_baseline_and_candidate_keep_equal_tools_and_deliver_the_chosen_instructions(
    fake_openai: FakeOpenAI,
    migrated_database: Path,
) -> None:
    fingerprints: list[str] = []
    for variant in ("baseline", "candidate"):
        fake_openai.reply("Ready.")
        result = run_case(
            "gpt-6-luna",
            CASE,
            client=fake_openai.client(),
            requests=fake_openai.requests,
            migrated_database=migrated_database,
            guidance=variant,
        )
        fingerprints.append(result["capability_fingerprint"])
        prompt = prompt_sent(fake_openai.requests[-1])
        assert (CONNECTOR_GUIDE_FIRST in prompt) == (variant == "candidate")
        assert ("quick, self-contained tasks rarely need one" in prompt) == (variant == "baseline")

    assert fingerprints[0] == fingerprints[1]


def test_duplicate_addresses_fail_the_requested_unique_list(
    fake_openai: FakeOpenAI, migrated_database: Path
) -> None:
    fake_openai.reply(ToolCall("Skill", {"name": "using-hunter"}))
    fake_openai.reply(leads(0))
    fake_openai.reply(leads(2))
    fake_openai.reply("anna@acme.com, ben@acme.com, anna@acme.com, cara@acme.com")

    result = run_case(
        "gpt-6-luna",
        CASE,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert not result["workflow_passed"]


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


def _woken_last(body: dict[str, Any]) -> bool:
    """A request whose newest message is a chat card's wake, Atlas's own "[The user pressed"."""
    said = [
        str(item.get("content", ""))
        for item in body.get("input", [])
        if item.get("role") == "user"
        and not str(item.get("content", "")).startswith('{"atlas_context_evidence"')
    ]
    return bool(said) and said[-1].startswith("[The user pressed")


def test_credit_workflow_continues_after_each_expected_review_and_user_followup(
    fake_openai: FakeOpenAI,
    migrated_database: Path,
) -> None:
    case = CASE | {
        "workflow": "verification",
        "instruction": "Find Priya Rao's email at acme.com and verify it using my Hunter credits.",
        "approve_expected_lookups": True,
    }
    # Each approval wakes Atlas in the chat (`api/chat_wakes.py`): those turns take these replies,
    # sent through SendToUser as a wake asks.
    for said in ("Found it; I'll verify it next.", "Verified."):
        fake_openai.reply(
            ToolCall("SendToUser", {"content": said, "end_turn": True}), when=_woken_last
        )
    fake_openai.reply(ToolCall("Skill", {"name": "using-hunter"}))
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hunter",
                "action": "Email-Finder",
                "arguments": {"domain": "acme.com", "full_name": "Priya Rao"},
            },
        )
    )
    fake_openai.reply("The finder is awaiting approval.")
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "hunter", "action": "Email-Verifier", "arguments": {"email": "priya@acme.com"}},
        )
    )
    fake_openai.reply("The verifier is awaiting approval.")
    fake_openai.reply("Hunter found priya@acme.com. Its verification status is unknown.")

    result = run_case(
        "gpt-6-luna",
        case,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["workflow_passed"]
    assert [decision["action"] for decision in result["review_decisions"]] == [
        "Email-Finder",
        "Email-Verifier",
    ]


def test_synthetic_user_does_not_approve_a_lookup_for_the_wrong_person(
    fake_openai: FakeOpenAI,
    migrated_database: Path,
) -> None:
    case = CASE | {
        "workflow": "verification",
        "instruction": "Find Priya Rao's email at acme.com and verify it using my Hunter credits.",
        "approve_expected_lookups": True,
    }
    fake_openai.reply(ToolCall("Skill", {"name": "using-hunter"}))
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hunter",
                "action": "Email-Finder",
                "arguments": {"domain": "acme.com", "full_name": "Sam Lee"},
            },
        )
    )
    fake_openai.reply("Waiting for approval.")

    result = run_case(
        "gpt-6-luna",
        case,
        client=fake_openai.client(),
        requests=fake_openai.requests,
        migrated_database=migrated_database,
    )

    assert result["review_decisions"] == []
    assert not any(name == "Email-Finder" for name, _ in result["provider_calls"])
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
