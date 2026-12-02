"""What the GitHub routine tests share (tests/api/test_github_routines_*.py): the deliveries
GitHub sends, a routine saved on a picked Repository, and its runs."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import engine_work
from tests.api import picked_repository, test_github_events
from tests.api.picked_repository import commit
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_github_events import (
    deliver,
    issue_comment,
    review,
    review_comment,
)
from tests.api.test_instant_sources import eventually
from tests.api.test_routine_tool import results
from tests.api.test_ws_coding_jobs import coding_agent, output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

github = picked_repository.github
fake_providers = picked_repository.fake_providers
picked = picked_repository.picked
route_broker = test_github_events.route_broker
app_options = test_github_events.app_options
named = test_github_events.named
route = test_github_events.route

INSTRUCTION = "Look over what changed on the pull request and tell Dana what needs her."
PR = 12
# Grok Bot's "babysit this PR" pack: merged and closed among them, so it ends itself.
BABYSIT = [
    "review-requested",
    "review-approved",
    "review-changes-requested",
    "review-commented",
    "pr-comment",
    "inline-review-comment",
    "review-thread-resolved",
    "review-thread-unresolved",
    "pr-pushed",
    "pr-merged",
    "pr-closed",
    "ci-passed",
    "ci-failed",
]


def delivery_base(
    repository: int = 1, full_name: str = "acme/private", sender: str = "octocat"
) -> Json:
    return {
        "repository": {"id": repository, "full_name": full_name},
        "installation": {"id": 7},
        "sender": {"login": sender, "type": "User"},
    }


def pull_request(
    action: str, pr: int = PR, *, author: str = "octocat", merged: bool = False, **base: Any
) -> Json:
    return {
        "action": action,
        "number": pr,
        "pull_request": {
            "number": pr,
            "title": "Keep the login redirect a 302",
            "html_url": f"https://github.com/acme/private/pull/{pr}",
            "user": {"login": author},
            "merged": merged,
            "head": {"ref": "fix-login", "sha": "abc1234"},
            "base": {"ref": "main"},
        },
        **delivery_base(**base),
    }


def submitted(state: str, pr: int = PR) -> Json:
    body = review(pr)
    return {
        **body,
        "review": {**body["review"], "state": state},
        "pull_request": {"number": pr, "user": {"login": "octocat"}},
    }


def thread(action: str, pr: int = PR) -> Json:
    return {
        "action": action,
        "thread": {"comments": [{"id": 90, "user": {"login": "dana"}}]},
        "pull_request": {"number": pr, "user": {"login": "octocat"}},
        **delivery_base(sender="dana"),
    }


def assigned(sender: str = "octocat") -> Json:
    return {
        "action": "assigned",
        "issue": {"number": 30, "title": "Logout loops too", "user": {"login": "dana"}},
        "assignee": {"login": "octocat"},
        **delivery_base(sender=sender),
    }


def suite(conclusion: str, pr: int | None = PR, branch: str = "fix-login") -> Json:
    return {
        "action": "completed",
        "check_suite": {
            "id": 11,
            "head_branch": branch,
            "head_sha": "abc1234",
            "status": "completed",
            "conclusion": conclusion,
            "app": {"name": "GitHub Actions"},
            "pull_requests": [{"number": pr}] if pr else [],
        },
        **delivery_base(),
    }


def github_account(rpc: Rpc) -> str:
    [account] = [c for c in rpc.call("connection.list")["connections"] if c["provider"] == "github"]
    return str(account["id"])


def saved(rpc: Rpc, **trigger: Any) -> Json:
    return rpc.call(
        "routine.save",
        {
            "name": "Login fix watch",
            "instruction": INSTRUCTION,
            "trigger": {
                "kind": "github",
                "repo": "acme/private",
                "connection_id": github_account(rpc),
                "repository_id": 1,
                **trigger,
            },
        },
    )["routine"]


def runs_of(rpc: Rpc, routine: Json) -> list[Json]:
    return [c for c in rpc.call("execution.list")["cards"] if c["routine_id"] == routine["id"]]


def ran(rpc: Rpc, routine: Json, count: int = 1) -> list[Json]:
    return eventually(lambda: runs_of(rpc, routine), lambda found: len(found) >= count)


def quiet(rpc: Rpc, routine: Json) -> list[Json]:
    time.sleep(engine_work.PASS_EVERY * 6)
    return runs_of(rpc, routine)


def starts_its_routine(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    kind: str,
    event: str,
    body: Json,
) -> None:
    """A routine on one event of the pull request: its delivery starts the routine's run, told
    the event and the Repository."""
    routine = saved(rpc, events=[kind], pr=PR)
    fake_openai.reply("Nothing on the pull request needs Dana.")

    assert deliver(browser, route, event, body, delivery="d-1").json()["accepted"] is True

    [card] = ran(rpc, routine)
    opening = next(str(b) for b in fake_openai.requests if INSTRUCTION in str(b))
    assert kind in opening
    assert "acme/private" in opening
    assert card["routine_id"] == routine["id"]


def event_rows(events: list[tuple[str, str, Json]]) -> list[Any]:
    """`events` as a test's rows, each named by its event."""
    return [pytest.param(kind, event, body, id=kind) for kind, event, body in events]


# The pull request's own events, then its reviews, comments and CI.
PULL_REQUEST_EVENTS = [
    ("pr-opened", "pull_request", pull_request("opened")),
    ("pr-pushed", "pull_request", pull_request("synchronize")),
    ("pr-merged", "pull_request", pull_request("closed", merged=True)),
    ("pr-closed", "pull_request", pull_request("closed")),
    ("review-requested", "pull_request", pull_request("review_requested")),
]
REVIEW_AND_CI_EVENTS = [
    ("review-approved", "pull_request_review", submitted("approved")),
    ("review-changes-requested", "pull_request_review", submitted("changes_requested")),
    ("review-commented", "pull_request_review", submitted("commented")),
    ("pr-comment", "issue_comment", issue_comment(PR)),
    ("inline-review-comment", "pull_request_review_comment", review_comment(PR)),
    ("review-thread-resolved", "pull_request_review_thread", thread("resolved")),
    ("review-thread-unresolved", "pull_request_review_thread", thread("unresolved")),
    ("ci-passed", "check_suite", suite("success")),
    ("ci-failed", "check_suite", suite("failure")),
]


def by(reviewed: Json, author: str) -> Json:
    """The review on a pull request `author` opened."""
    return {**reviewed, "pull_request": {"number": PR, "user": {"login": author}}}


def asked(fake_openai: FakeOpenAI, rpc: Rpc, trigger: Json, words: str) -> Json:
    """The user asks Atlas in a chat, and Atlas saves a routine with `trigger`; what the
    routine tool answered."""
    creates(
        fake_openai,
        {
            "name": "Babysit the login fix",
            "prompt": INSTRUCTION,
            "description": "Keeps an eye on the login fix's pull request until it lands.",
            "trigger": {"type": "github", **trigger},
        },
    )
    fake_openai.reply("I'm watching the pull request until it's merged or closed.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, words)
    eventually(
        lambda: rpc.call("task.list", {"session_id": session})["tasks"],
        lambda found: bool(found) and all(t["status"] == "completed" for t in found),
    )
    [answered] = results(fake_openai, "UpdateRoutine")
    return answered


def listed(rpc: Rpc) -> list[Json]:
    return rpc.call("routine.list")["routines"]


LOGOUT: Json = {
    "action": "launch",
    "prompt": "Logging out loops back to the login page. Fix it and add a test.",
    "repo": "acme/private",
    "title": "Fix the logout loop",
}


def routine_runs(rpc: Rpc) -> list[Json]:
    return [t for t in rpc.call("task.list")["tasks"] if t["subagent_type"] == "routineRun"]


def routines_job_done(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, route: str, cloud: FakeCloudComputer
) -> tuple[Json, Json, str]:
    """A routine whose run launched a coding job, the job done and its pull request opened, and
    the run ended: the routine, that run and the job's id."""
    routine = saved(rpc, events=["issue-assigned"], user_allowlist=["dana"])
    fake_openai.reply(coding_agent(LOGOUT))
    fake_openai.reply("A coding job is on the logout loop Dana assigned.")
    deliver(browser, route, "issues", assigned(sender="dana"), delivery="a-1")
    eventually(lambda: [t for t in routine_runs(rpc) if t["status"] == "waiting"], bool)
    job_id = output(fake_openai, "launch")["job_id"]
    commit(cloud.coding_checkout(job_id), {"logout.py": "redirect('/')\n"}, "Fix the logout")
    fake_openai.reply("The logout fix is done; its pull request is open.")
    cloud.finish_coding_job(job_id, summary="The logout redirect is fixed.")
    [run] = eventually(lambda: [t for t in routine_runs(rpc) if t["status"] == "completed"], bool)
    return routine, run, job_id


def one_routine(rpc: Rpc, routine: Json) -> Json:
    [found] = [r for r in listed(rpc) if r["id"] == routine["id"]]
    return found
