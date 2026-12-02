"""Merging a pull request through GitHub's own MCP server (`.scratch/coding-agents/spec.md`,
Merging): Atlas first reads the pull request's mergeable state and its check runs and refuses,
saying why, when either isn't clear; a merge the user asked for goes without a card, any other
waits on its approval card, and work nobody asked for never merges
(docs/adr/2026-11-07-atlas-merges-a-pull-request-when-its-checks-pass.md)."""

import json
from contextlib import closing
from typing import Any

import pytest

from atlas.store import routines
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import settled
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_github_mcp import github as github
from tests.api.test_ws_github_mcp import pending, read
from tests.api.test_ws_github_mcp import rpc as rpc
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.reviewer import review, unasked

type Json = dict[str, Any]

MERGE = {"owner": "acme", "repo": "private", "pullNumber": 9}
MERGING = {"app": "github", "action": "merge_pull_request", "arguments": MERGE}
HEAD = "a" * 40


def a_pull_request(
    github: FakeGitHub, *, mergeable: bool | None = True, checks: list[Json] | None = None
) -> None:
    """acme/private's pull request #9, from atlas/fix-typo into main, with its head's check
    runs (one that passed, unless given)."""
    github.pulls[9] = {
        "number": 9,
        "state": "open",
        "mergeable": mergeable,
        "head": {"ref": "atlas/fix-typo", "sha": HEAD},
        "base": {"ref": "main"},
    }
    github.check_runs[HEAD] = (
        checks
        if checks is not None
        else [{"name": "test", "status": "completed", "conclusion": "success"}]
    )


def merges(github: FakeGitHub) -> list[tuple[str, Json]]:
    return [call for call in github.mcp.tool_calls if call[0] == "merge_pull_request"]


def did(rpc: Rpc) -> list[Json]:
    """What Atlas did with cards behind it, newest first, as What Atlas did lists it."""
    records = rpc.call("trail.list", {"kind": "did"})["records"]
    return [record for record in records if record["id"].startswith("card:")]


def test_a_merge_the_user_asked_for_goes_without_a_card_once_its_checks_pass(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    a_pull_request(github)
    github.mcp.answer("merge_pull_request", {"merged": True, "sha": "b" * 40})

    result = read(fake_openai, rpc, "merge_pull_request", MERGE)

    assert result["status"] == "sent"
    assert merges(github) == [("merge_pull_request", MERGE)]
    assert pending(rpc) == []
    [record] = did(rpc)
    assert record["went_without_card"] is True


@pytest.mark.parametrize(
    ("mergeable", "checks", "why"),
    [
        (
            True,
            [
                {"name": "lint", "status": "completed", "conclusion": "success"},
                {"name": "test", "status": "completed", "conclusion": "failure"},
            ],
            "Not merged: pull request #9's check test failed.",
        ),
        (
            True,
            [{"name": "test", "status": "completed", "conclusion": "timed_out"}],
            "Not merged: pull request #9's check test failed.",
        ),
        (
            True,
            [{"name": "test", "status": "in_progress", "conclusion": None}],
            "Not merged: pull request #9's check test hasn't finished.",
        ),
        (
            False,
            [{"name": "test", "status": "completed", "conclusion": "success"}],
            "Not merged: pull request #9 has conflicts with main.",
        ),
        (
            # GitHub hasn't worked out yet whether it can be merged.
            None,
            [{"name": "test", "status": "completed", "conclusion": "success"}],
            "Not merged: GitHub hasn't yet worked out whether pull request #9 can be merged.",
        ),
    ],
)
def test_a_failing_or_pending_check_or_a_conflict_refuses_the_merge_saying_why(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    github: FakeGitHub,
    mergeable: bool | None,
    checks: list[Json],
    why: str,
) -> None:
    a_pull_request(github, mergeable=mergeable, checks=checks)

    result = read(fake_openai, rpc, "merge_pull_request", MERGE)

    assert result["error"].startswith(why + " Nothing was sent.")
    assert "uncertain" not in result
    assert merges(github) == []
    assert pending(rpc) == []


UNASKED = "Nobody asked for pull request #9 to be merged."


def merge_nobody_asked_for(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    """A chat in which Atlas merges #9 though the user didn't ask: Auto Review blocks it, and
    Atlas's retry asks for its approval card, which is returned."""
    review(fake_openai, unasked(UNASKED, "everyone working in acme/private"))
    fake_openai.reply(ToolCall("RunAppAction", MERGING, call_id="call-1"))
    retry = {**MERGING, "request_approval": True, "block_reason": UNASKED}
    fake_openai.reply(ToolCall("RunAppAction", retry, call_id="call-2"))
    fake_openai.reply("Done.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "How's pull request #9 doing?")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    return card


def test_a_merge_the_user_didnt_ask_for_waits_on_its_approval_card(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    a_pull_request(github)

    card = merge_nobody_asked_for(fake_openai, rpc)

    assert (card["kind"], card["status"]) == ("auto_review.action", "pending")
    assert merges(github) == []
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert merges(github) == [("merge_pull_request", MERGE)]
    [record] = did(rpc)
    assert record["went_without_card"] is False


def test_a_check_that_fails_before_the_user_approves_holds_the_merge_back(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    a_pull_request(github)
    card = merge_nobody_asked_for(fake_openai, rpc)
    github.check_runs[HEAD] = [{"name": "test", "status": "completed", "conclusion": "failure"}]

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "failed"
    assert merges(github) == []


NOT_ASKED = (
    "Not run: Atlas runs GitHub's merge_pull_request only when the user asks for it, or in a"
    " routine they set up that says to. Nothing was sent."
)


def routine(rpc: Rpc, instruction: str) -> str:
    """A routine the user saves, running every weekday on `instruction`."""
    return rpc.call(
        "routine.save",
        {
            "name": "Pull request #9",
            "instruction": instruction,
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1-5"},
        },
    )["routine"]["id"]


def run_merging(rpc: Rpc, fake_openai: FakeOpenAI, routine_id: str) -> Json:
    """The routine run once, its model merging #9: what the merge gave back."""
    fake_openai.reply(ToolCall("RunAppAction", MERGING, call_id="call-1"))
    fake_openai.reply("Done.")
    task = settled(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])
    assert task["status"] == "completed"
    output = next(
        item
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    found: Json = json.loads(output["output"])
    return found


@pytest.mark.parametrize(
    "instruction",
    [
        "Each weekday, merge pull request #9 in acme/private once it's green.",
        "Merge it once checks pass.",
        "Watch pull request #9 in acme/private and merge it when its checks pass.",
        "Auto-merge pull request #9 in acme/private once it's green.",
    ],
)
def test_a_routine_the_user_set_up_to_merge_merges_once_the_checks_pass(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, instruction: str
) -> None:
    a_pull_request(github)
    routine_id = routine(rpc, instruction)

    result = run_merging(rpc, fake_openai, routine_id)

    assert "error" not in result
    assert merges(github) == [("merge_pull_request", MERGE)]


@pytest.mark.parametrize(
    "instruction",
    [
        "Each weekday, tell me how pull request #9 in acme/private is doing.",
        # The word, but no instruction to merge: forbidden, or a state to wait for or report.
        "Watch pull request #9 in acme/private, but never merge it.",
        "Don't merge pull request #9 in acme/private; tell me when it's green.",
        "Babysit pull request #9 in acme/private until merged.",
        "Tell me when pull request #9 in acme/private is merge-ready.",
        "Tell me when pull request #9 in acme/private is ready to merge.",
        "Fix the merge conflicts on pull request #9 in acme/private.",
    ],
)
def test_a_routine_the_user_didnt_ask_to_merge_never_merges(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, instruction: str
) -> None:
    a_pull_request(github)
    routine_id = routine(rpc, instruction)

    result = run_merging(rpc, fake_openai, routine_id)

    assert result["error"].startswith(NOT_ASKED)
    assert merges(github) == []
    assert pending(rpc) == []


@pytest.mark.parametrize(
    ("state", "why"),
    [
        ("failure", "Not merged: pull request #9's check ci/circleci failed."),
        ("error", "Not merged: pull request #9's check ci/circleci failed."),
        ("pending", "Not merged: pull request #9's check ci/circleci hasn't finished."),
    ],
)
def test_a_failing_or_pending_commit_status_refuses_the_merge_as_a_check_run_does(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, state: str, why: str
) -> None:
    a_pull_request(github)
    github.statuses[HEAD] = [{"context": "ci/circleci", "state": state}]

    result = read(fake_openai, rpc, "merge_pull_request", MERGE)

    assert result["error"].startswith(why + " Nothing was sent.")
    assert merges(github) == []


def test_a_pull_request_whose_checks_are_commit_statuses_alone_merges_once_they_pass(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    a_pull_request(github, checks=[])
    github.statuses[HEAD] = [{"context": "ci/circleci", "state": "success"}]
    github.mcp.answer("merge_pull_request", {"merged": True, "sha": "b" * 40})

    result = read(fake_openai, rpc, "merge_pull_request", MERGE)

    assert result["status"] == "sent"
    assert merges(github) == [("merge_pull_request", MERGE)]


NO_CHECKS = "Not merged: pull request #9 has no checks at all."


def merge_asked_in(fake_openai: FakeOpenAI, rpc: Rpc, words: str) -> Json:
    """A chat in which the user says `words` and Atlas merges #9: what the merge gave back."""
    fake_openai.reply(ToolCall("RunAppAction", MERGING, call_id="call-1"))
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], words)
    output = next(
        item
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    found: Json = json.loads(output["output"])
    return found


@pytest.mark.parametrize(
    "words",
    [
        "Merge pull request #9 in acme/private.",
        "Merge pull request #12 in acme/private anyway, it has no checks.",
        "Merge it anyway.",
        "Should I merge #9 anyway? Tell me what you think.",
    ],
)
def test_a_pull_request_with_no_checks_at_all_is_not_merged(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, words: str
) -> None:
    a_pull_request(github, checks=[])
    github.mcp.answer("merge_pull_request", {"merged": True, "sha": "b" * 40})

    result = merge_asked_in(fake_openai, rpc, words)

    assert result["error"].startswith(NO_CHECKS)
    assert "Nothing was sent." in result["error"]
    assert merges(github) == []
    assert pending(rpc) == []


@pytest.mark.parametrize(
    "words",
    [
        "Merge pull request #9 in acme/private anyway, it has no checks.",
        "merge PR 9 without checks",
        "https://github.com/acme/private/pull/9 has no CI. Merge it anyway.",
    ],
)
def test_a_pull_request_with_no_checks_merges_when_the_user_named_it_and_said_merge_it_anyway(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub, words: str
) -> None:
    a_pull_request(github, checks=[])
    github.mcp.answer("merge_pull_request", {"merged": True, "sha": "b" * 40})

    result = merge_asked_in(fake_openai, rpc, words)

    assert result["status"] == "sent"
    assert merges(github) == [("merge_pull_request", MERGE)]


def test_work_atlas_started_itself_never_merges_though_it_says_to(
    fake_openai: FakeOpenAI, rpc: Rpc, github: FakeGitHub
) -> None:
    """A Wake-up's follow-up, as a Round's and a Wake-up's own work is: Atlas's own."""
    a_pull_request(github)
    routine_id = routine(rpc, "Merge pull request #9 in acme/private once it's green.")
    with closing(connect()) as database:
        routines.made_by_atlas(database, routine_id, "atlas_initiated", "a-wake-up")
        database.commit()

    result = run_merging(rpc, fake_openai, routine_id)

    assert result["error"].startswith(NOT_ASKED)
    assert merges(github) == []
    assert pending(rpc) == []
