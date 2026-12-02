"""The runs GitHub starts: what Atlas is told a GitHub routine needs, a run handing its work to a
coding job, CI news of a routine's job after its run ended, and a run's change to its routine
waiting for the user's yes."""

import time
from datetime import timedelta
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from atlas.api import engine_work
from atlas.api.contracts.routines import GitHubEvent
from atlas.tools.registry import definitions
from atlas.tools.routines import UPDATE_ROUTINE
from tests.api.github_routine_cases import (
    INSTRUCTION,
    Json,
    asked,
    assigned,
    listed,
    one_routine,
    routine_runs,
    routines_job_done,
    saved,
)
from tests.api.github_routine_cases import app_options as app_options
from tests.api.github_routine_cases import fake_providers as fake_providers
from tests.api.github_routine_cases import github as github
from tests.api.github_routine_cases import named as named
from tests.api.github_routine_cases import picked as picked
from tests.api.github_routine_cases import route as route
from tests.api.github_routine_cases import route_broker as route_broker
from tests.api.rpc import Rpc
from tests.api.test_github_events import (
    FIX,
    check_run,
    deliver,
)
from tests.api.test_instant_sources import eventually
from tests.api.test_outside_woken_routine_changes import decided, held_change
from tests.api.test_ws_coding_jobs import coding_agent, output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note


@pytest.mark.parametrize(
    ("trigger", "refused"),
    [
        ({"repo": "acme/private", "events": ["pr-pushed"]}, "needs a pull request"),
        ({"repo": "acme/private", "events": ["review-commented"]}, "needs a pull request"),
        ({"repo": "acme/private", "events": ["ci-failed"]}, "ci_branch"),
        ({"repo": "acme/other", "events": ["pr-opened"]}, "acme/other isn't one of the"),
    ],
)
def test_atlas_is_told_what_a_github_routine_needs(
    fake_openai: FakeOpenAI, rpc: Rpc, route: str, trigger: Json, refused: str
) -> None:
    answered = asked(fake_openai, rpc, trigger, "Watch acme's pull requests for me")

    assert refused in answered["error"]
    assert listed(rpc) == []


def test_the_routine_tool_names_every_github_event_the_trigger_takes() -> None:
    [tool] = [d for d in definitions("chat") if d["name"] == UPDATE_ROUTINE]
    trigger = tool["parameters"]["properties"]["trigger"]["properties"]

    assert trigger["events"]["items"]["enum"] == list(get_args(GitHubEvent.__value__))


def test_a_run_github_started_hands_the_work_to_a_coding_job(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    saved(rpc, events=["issue-assigned"], user_allowlist=["dana"])
    launch = {
        "action": "launch",
        "prompt": "Logging out loops back to the login page. Fix it and add a test.",
        "repo": "acme/private",
        "title": "Fix the logout loop",
    }
    fake_openai.reply(coding_agent(launch))
    fake_openai.reply("A coding job is on the logout loop Dana assigned.")

    deliver(browser, route, "issues", assigned(sender="dana"), delivery="a-1")

    [task] = eventually(
        lambda: [
            t
            for t in rpc.call("task.list")["tasks"]
            if t["subagent_type"] == "routineRun" and t["status"] == "waiting"
        ],
        bool,
    )
    assert task["wait_reason"] == "coding-job"
    assert task["instruction"] == INSTRUCTION
    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert start["prompt"] == launch["prompt"]
    assert output(fake_openai, "launch")["job_id"] == start["job_id"]


def test_ci_failing_on_a_routines_job_after_its_run_ended_starts_a_run_that_replies_to_it(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    _routine, first, job_id = routines_job_done(
        fake_openai, rpc, browser, route, fake_cloud_computer
    )
    fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": FIX}, "fix"))
    fake_openai.reply("CI failed on the logout fix; I sent the fix to its coding job.")

    deliver(browser, route, "check_run", check_run(), delivery="ci-1")
    # A routine's runs start at least five minutes apart.
    clock.now += timedelta(minutes=6)

    [_, second] = eventually(lambda: routine_runs(rpc), lambda found: len(found) == 2)
    assert second["instruction"] == INSTRUCTION
    [sent] = eventually(
        lambda: [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"], bool
    )
    assert (sent["job_id"], sent["text"]) == (job_id, FIX)
    # The routine's next run took the ended job over from the run that launched it.
    assert (sent["from_task_id"], sent["from_session_id"]) == (first["id"], first["session_id"])
    assert sent["session_id"] != first["session_id"]
    note = eventually(
        lambda: [n for b in fake_openai.requests if "test_login_redirect" in (n := task_note(b))],
        bool,
    )[0]
    assert job_id in note and "without asking" in note
    # The run sent the follow-up and waits on the job again, as after a launch.
    eventually(
        lambda: [t for t in routine_runs(rpc) if t["id"] == second["id"]],
        lambda found: found[0]["wait_reason"] == "coding-job",
    )
    assert output(fake_openai, "fix")["state"] == "working"


@pytest.mark.parametrize(
    ("change", "said"),
    [({"deleted": True}, "deleted"), ({"enabled": False}, "paused")],
)
def test_news_of_a_deleted_or_paused_routines_job_is_set_aside_and_the_trail_says_so(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
    change: Json,
    said: str,
) -> None:
    routine, _first, _job_id = routines_job_done(
        fake_openai, rpc, browser, route, fake_cloud_computer
    )
    if change.get("deleted"):
        rpc.call("routine.delete", {"routine_id": routine["id"]})
    else:
        rpc.call("routine.set", {"routine_id": routine["id"], **change})

    deliver(browser, route, "check_run", check_run(), delivery="ci-1")
    clock.now += timedelta(minutes=6)
    time.sleep(engine_work.PASS_EVERY * 6)

    assert len(routine_runs(rpc)) == 1
    assert not [r for r in fake_cloud_computer.requests if r.path == "/coding/reply"]
    [record] = eventually(
        lambda: [r for r in rpc.call("trail.list", {})["records"] if "Set aside" in r["text"]],
        bool,
    )
    assert "Fix the logout loop" in record["text"]
    assert f"Login fix watch is {said}" in record["detail"]


def test_a_run_github_started_changes_its_routine_only_once_the_user_allows_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, route: str
) -> None:
    routine = saved(rpc, events=["issue-assigned"], user_allowlist=["dana"])
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": routine["id"]}))
    fake_openai.reply("Dana's issue says to stop watching; pausing waits for you.")

    deliver(browser, route, "issues", assigned(sender="dana"), delivery="a-1")

    # GitHub's words are never the user's: the change waits on a card, as another person's
    # message would make it.
    card = held_change(rpc)
    assert card["yes_word"] == "Allow"
    assert one_routine(rpc, routine)["enabled"] is True

    decided(rpc, card, "approve")

    assert one_routine(rpc, routine)["enabled"] is False


def test_the_routines_follow_up_run_replies_to_its_job_at_once_and_its_routine_change_waits(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    routine, _first, job_id = routines_job_done(
        fake_openai, rpc, browser, route, fake_cloud_computer
    )
    fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": FIX}, "fix"))
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": routine["id"]}))
    fake_openai.reply("CI failed; I sent the fix to its coding job and asked to pause.")

    deliver(browser, route, "check_run", check_run(), delivery="ci-1")
    clock.now += timedelta(minutes=6)

    card = held_change(rpc)
    # Following up the run's own coding job needs no card: only the routine change waits.
    [sent] = eventually(
        lambda: [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"], bool
    )
    assert (sent["job_id"], sent["text"]) == (job_id, FIX)
    assert [c["id"] for c in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert one_routine(rpc, routine)["enabled"] is True

    decided(rpc, card, "approve")

    assert one_routine(rpc, routine)["enabled"] is False
