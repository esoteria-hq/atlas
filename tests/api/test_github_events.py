"""GitHub tells Atlas of its changes through the GitHub App's one webhook: connecting GitHub routes
the user's installations to a route of the profile's own; a delivery is checked by its signature
and kept as a receipt, for the picked Repositories only. CI failing, a review or a comment on the
pull request of one of Atlas's own coding jobs wakes the run that owns the job, which sends the fix
to the same job without asking. Routines GitHub starts: `test_github_routines_*.py`."""

import hashlib
import hmac
import json
import time
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import engine_work
from tests.api import picked_repository
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import FakeMac, mac_on_the_line
from tests.api.picked_repository import commit
from tests.api.rpc import Rpc
from tests.api.test_instant_sources import eventually
from tests.api.test_outside_woken_routine_changes import decided, held_change
from tests.api.test_ws_coding_job_on_the_mac import PR as MAC_PR_URL
from tests.api.test_ws_coding_job_on_the_mac import done, ended, launched_always, working
from tests.api.test_ws_coding_jobs import RELAY, coding_agent, output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note
from tests.fakes.fake_route_broker import FakeRouteBroker

type Json = dict[str, Any]

github = picked_repository.github
fake_providers = picked_repository.fake_providers
picked = picked_repository.picked

SECRET = "github-app-webhook-secret-0123"
APP_CLIENT = "Iv1.atlas-app"
LAUNCH: Json = {
    "action": "launch",
    "prompt": "The login page loops back to itself after a correct password. Fix it.",
    "repo": "acme/private",
    "title": "Fix the login",
}
# The pull request the server opens for a coding job on the pretend GitHub.
PR = 9
FIX = "CI fails on test_login_redirect: make the redirect a 302 again."


@pytest.fixture
def route_broker() -> FakeRouteBroker:
    return FakeRouteBroker()


@pytest.fixture
def app_options(
    route_broker: FakeRouteBroker, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    # Connecting GitHub is a change Atlas looks at (its Wake-up), before any test's own run.
    fake_openai.reply("Connected source assessed privately.")
    monkeypatch.setenv("GITHUB_APP_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("GITHUB_APP_CLIENT_ID", APP_CLIENT)
    return {"run_briefs": False, "observe_sources": True, "route_broker": route_broker}


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


@pytest.fixture
def route(picked: str, route_broker: FakeRouteBroker, rpc: Rpc) -> str:
    """The profile's own route behind the GitHub App's webhook, routed as GitHub connected, once
    the connection's Wake-up has ended."""
    [asked] = eventually(lambda: route_broker.ops("github"), bool)
    eventually(
        lambda: rpc.call("task.list")["tasks"],
        lambda found: bool(found) and all(t["status"] == "completed" for t in found),
    )
    return str(asked["route"])


def _base(repository: int = 1, full_name: str = "acme/private", installation: int = 7) -> Json:
    return {
        "repository": {"id": repository, "full_name": full_name},
        "installation": {"id": installation},
        "sender": {"login": "octocat", "type": "User"},
    }


def check_run(pr: int = PR, conclusion: str = "failure", **base: Any) -> Json:
    return {
        "action": "completed",
        "check_run": {
            "id": 5,
            "name": "test",
            "head_sha": "abc1234",
            "status": "completed",
            "conclusion": conclusion,
            "html_url": "https://github.com/acme/private/runs/5",
            "output": {
                "title": "1 test failed",
                "summary": "test_login_redirect: expected 302, got 200",
            },
            "check_suite": {"id": 11},
            "pull_requests": [{"number": pr, "head": {"ref": "atlas/job", "sha": "abc1234"}}],
        },
        **_base(**base),
    }


def review(pr: int = PR) -> Json:
    return {
        "action": "submitted",
        "review": {
            "id": 70,
            "state": "changes_requested",
            "body": "Please keep the remember-me cookie as it was.",
            "user": {"login": "dana"},
            "html_url": f"https://github.com/acme/private/pull/{pr}#pullrequestreview-70",
        },
        "pull_request": {"number": pr},
        **_base(),
    }


def issue_comment(pr: int = PR, **comment: Any) -> Json:
    return {
        "action": "created",
        "issue": {"number": pr, "pull_request": {"url": f"https://api.github.com/pulls/{pr}"}},
        "comment": {
            "id": 80,
            "body": "Can you also add a test for the logout redirect?",
            "user": {"login": "dana"},
            "html_url": f"https://github.com/acme/private/pull/{pr}#issuecomment-80",
            **comment,
        },
        **_base(),
    }


def review_comment(pr: int = PR) -> Json:
    return {
        "action": "created",
        "comment": {
            "id": 90,
            "body": "This redirect should keep the query string.",
            "path": "login.py",
            "line": 3,
            "user": {"login": "dana"},
            "html_url": f"https://github.com/acme/private/pull/{pr}#discussion_r90",
        },
        "pull_request": {"number": pr},
        **_base(),
    }


def deliver(
    browser: TestClient,
    route: str,
    event: str,
    body: Json,
    *,
    delivery: str,
    signature: str | None = None,
) -> Any:
    raw = json.dumps(body).encode()
    signed = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return browser.post(
        "/events/github/" + route,
        content=raw,
        headers={
            "X-GitHub-Event": event,
            "X-GitHub-Delivery": delivery,
            "X-Hub-Signature-256": signed if signature is None else signature,
        },
    )


def _launched_and_done(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> tuple[str, str]:
    """A coding job launched in a chat and done, its pull request opened by the server."""
    fake_openai.reply(coding_agent(LAUNCH))
    fake_openai.reply("On the login fix now.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in acme/private")
    job_id = output(fake_openai, "launch")["job_id"]
    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "redirect()\n"}, "Fix it")
    fake_openai.reply("The login fix is done; its pull request is open.")
    fake_cloud_computer.finish_coding_job(job_id, summary="The redirect is fixed.")
    rpc.events_until_complete(session_id=session)
    return session, job_id


def _replies(fake_cloud_computer: FakeCloudComputer) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"]


def _note_with(fake_openai: FakeOpenAI, words: str) -> str:
    """The first Task note the model was sent with `words` in it."""
    return next(note for body in fake_openai.requests if words in (note := task_note(body)))


def _quiet(rpc: Rpc, session: str) -> list[Json]:
    """The session's tasks once a few passes have gone by."""
    time.sleep(engine_work.PASS_EVERY * 6)
    return rpc.call("task.list", {"session_id": session})["tasks"]


def test_a_signed_delivery_is_kept_once_and_an_unsigned_or_wrongly_signed_one_refused(
    browser: TestClient, route: str
) -> None:
    kept = deliver(browser, route, "check_run", check_run(pr=12), delivery="d-1")
    again = deliver(browser, route, "check_run", check_run(pr=12), delivery="d-1")
    unsigned = deliver(browser, route, "check_run", check_run(), delivery="d-2", signature="")
    wrong = deliver(
        browser, route, "check_run", check_run(), delivery="d-3", signature="sha256=" + "0" * 64
    )
    elsewhere = deliver(browser, "b" * 32, "check_run", check_run(), delivery="d-4")

    assert (kept.status_code, kept.json()) == (200, {"accepted": True, "duplicate": False})
    assert again.json() == {"accepted": True, "duplicate": True}
    assert unsigned.status_code == 401
    assert wrong.status_code == 401
    assert elsewhere.status_code == 404


def test_events_outside_the_picked_repositories_or_installations_are_dropped(
    browser: TestClient, route: str
) -> None:
    other = deliver(
        browser, route, "check_run", check_run(repository=2, full_name="acme/other"), delivery="o"
    )
    installation = deliver(browser, route, "check_run", check_run(installation=8), delivery="i")
    ping = deliver(browser, route, "ping", {"zen": "Keep it simple.", "hook_id": 1}, delivery="p")

    assert other.json() == {"accepted": False, "duplicate": False}
    assert installation.json() == {"accepted": False, "duplicate": False}
    assert ping.json() == {"accepted": False, "duplicate": False}


def test_ci_failing_on_a_coding_jobs_pull_request_wakes_its_run_which_replies_to_the_same_job(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, job_id = _launched_and_done(fake_openai, rpc, fake_cloud_computer)
    [launching] = rpc.call("task.list", {"session_id": session})["tasks"]
    fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": FIX}, "fix"))
    said = "CI failed on the login fix's pull request; I sent the fix to the job."
    fake_openai.reply(
        ToolCall("SendToUser", {"content": said, "end_turn": True, "coding_jobs": [job_id]})
    )

    delivered = deliver(browser, route, "check_run", check_run(), delivery="ci-1")
    rpc.events_until_complete(session_id=session)

    assert delivered.json() == {"accepted": True, "duplicate": False}
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert history[-1]["text"] == said
    note = _note_with(fake_openai, "test_login_redirect")
    assert "test_login_redirect: expected 302, got 200" in note
    assert "“test”" in note and "failure" in note
    assert f"acme/private#{PR}" in note
    assert job_id in note
    assert "without asking" in note
    [sent] = _replies(fake_cloud_computer)
    assert (sent["job_id"], sent["text"]) == (job_id, FIX)
    # The chat's next turn took the ended job over, as a typed follow-up does.
    assert sent["from_task_id"] == launching["id"]
    assert output(fake_openai, "fix")["state"] == "working"


@pytest.mark.parametrize(
    ("event", "body", "said"),
    [
        ("pull_request_review", review(), "Please keep the remember-me cookie as it was."),
        ("issue_comment", issue_comment(), "Can you also add a test for the logout redirect?"),
        ("pull_request_review_comment", review_comment(), "login.py"),
    ],
)
def test_a_review_or_a_comment_on_it_wakes_the_run_which_replies_to_the_same_job(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
    event: str,
    body: Json,
    said: str,
) -> None:
    session, job_id = _launched_and_done(fake_openai, rpc, fake_cloud_computer)
    asked = "Address dana's review on the pull request."
    fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": asked}, "fix"))
    fake_openai.reply("dana left a review; I sent it to the same coding job.")

    deliver(browser, route, event, body, delivery="r-1")
    rpc.events_until_complete(session_id=session)

    note = _note_with(fake_openai, said)
    assert said in note
    assert "dana" in note
    [sent] = _replies(fake_cloud_computer)
    assert (sent["job_id"], sent["text"]) == (job_id, asked)


def test_the_turn_githubs_news_starts_replies_at_once_but_a_routine_change_waits_on_a_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Deploy notes",
            "instruction": "Write the deploy notes.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]
    _session, job_id = _launched_and_done(fake_openai, rpc, fake_cloud_computer)
    asked = "Address dana's comment on the pull request."
    fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": asked}, "fix"))
    # A commenter's words asking Atlas to stop a routine are theirs, not the user's.
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": routine["id"]}))
    fake_openai.reply("dana commented; I sent it to the coding job and asked to pause.")

    deliver(browser, route, "issue_comment", issue_comment(), delivery="c-1")

    card = held_change(rpc)
    [sent] = _replies(fake_cloud_computer)
    assert (sent["job_id"], sent["text"]) == (job_id, asked)
    assert [c["id"] for c in rpc.call("approval.list")["cards"]] == [card["id"]]

    decided(rpc, card, "approve")

    [paused] = [r for r in rpc.call("routine.list")["routines"] if r["id"] == routine["id"]]
    assert paused["enabled"] is False


def test_an_event_on_another_pull_request_starts_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    session, _job_id = _launched_and_done(fake_openai, rpc, fake_cloud_computer)
    before = rpc.call("task.list", {"session_id": session})["tasks"]
    asked = len(fake_openai.requests)

    kept = [
        deliver(browser, route, "check_run", check_run(pr=12), delivery="x-1"),
        deliver(browser, route, "pull_request_review", review(pr=12), delivery="x-2"),
        deliver(browser, route, "issue_comment", issue_comment(pr=12), delivery="x-3"),
    ]

    # Kept for routines, and nothing woken.
    assert [each.json()["accepted"] for each in kept] == [True, True, True]
    assert _quiet(rpc, session) == before
    assert len(fake_openai.requests) == asked
    assert _replies(fake_cloud_computer) == []


def test_the_servers_own_push_and_pull_request_and_atlass_own_comment_wake_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    session, job_id = _launched_and_done(fake_openai, rpc, fake_cloud_computer)
    before = rpc.call("task.list", {"session_id": session})["tasks"]
    asked = len(fake_openai.requests)
    opened = {"action": "opened", "number": PR, "pull_request": {"number": PR}, **_base()}
    pushed = {"ref": f"refs/heads/atlas/{job_id}", "after": "abc1234", **_base()}
    passed = check_run(conclusion="success")
    ours = issue_comment(
        body="Atlas sent this to its coding job.",
        performed_via_github_app={"id": 1, "client_id": APP_CLIENT, "slug": "atlas"},
    )

    kept = [
        deliver(browser, route, "pull_request", opened, delivery="s-1"),
        deliver(
            browser, route, "pull_request", {**opened, "action": "synchronize"}, delivery="s-2"
        ),
        deliver(browser, route, "push", pushed, delivery="s-3"),
        deliver(browser, route, "check_run", passed, delivery="s-4"),
        deliver(browser, route, "issue_comment", ours, delivery="s-5"),
    ]

    assert [each.json()["accepted"] for each in kept] == [True] * 5
    assert _quiet(rpc, session) == before
    assert len(fake_openai.requests) == asked
    assert _replies(fake_cloud_computer) == []


def test_github_is_monitoring_once_its_installations_are_routed(
    rpc: Rpc, route: str, route_broker: FakeRouteBroker
) -> None:
    [asked] = route_broker.ops("github")
    [health] = [h for h in rpc.call("source.list")["connections"] if h["provider"] == "github"]
    [capability] = [c for c in rpc.call("source.list")["catalogue"] if c["provider"] == "github"]

    assert asked["token"]
    assert health["state"] == "monitoring", health["reason"]
    assert capability["transport"] == "push"


# The pull request the user's `gh` opened for a coding job on their Mac.
MAC_PR = 12


@contextmanager
def _mac_on_line(client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI) -> Generator[FakeMac]:
    """The user's Mac on the line, once the Wake-up its coming on line starts has ended."""
    # The Mac coming on line is a change these tests' Atlas looks at: its reply is scripted before
    # the Mac connects, which the Wake-up can otherwise ask first and fail on, and the Wake-up
    # ends first, so it takes no reply scripted for the chat.
    fake_openai.reply("The user's Mac is on line; nothing to do.")
    with mac_on_the_line(client, "mac_commands") as mac:
        eventually(
            lambda: [
                t for t in rpc.call("task.list")["tasks"] if "device.ready" in t["instruction"]
            ],
            lambda found: bool(found) and all(t["status"] == "completed" for t in found),
        )
        yield mac


def _mac_job_done(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    mac: FakeMac,
    github: FakeGitHub,
    head: str,
    ended_on: str = "",
) -> tuple[str, str]:
    """A coding job on the user's Mac (`_mac_on_line`) launched in a chat and done on `ended_on`
    (its Work branch for ""), its pull request (whose head GitHub says is `head`, or the job's Work
    branch for "") told over the line; once the engine has asked GitHub about it."""
    session, job_id, _start = launched_always(client, rpc, fake_openai, mac)
    github.pulls[MAC_PR] = {
        "number": MAC_PR,
        "html_url": MAC_PR_URL,
        "draft": False,
        "head": {"ref": head or f"atlas/{job_id}", "repo": {"full_name": "acme/private"}},
        "base": {"ref": "main", "repo": {"full_name": "acme/private"}},
    }
    fake_openai.reply("The login fix is done on your Mac; here's the pull request.")
    ended(mac, done(job_id, branch=ended_on or f"atlas/{job_id}"))
    rpc.events_until_complete(session_id=session)
    eventually(
        lambda: [r for r in github.requests if r.url.path.endswith(f"/pulls/{MAC_PR}")], bool
    )
    time.sleep(engine_work.PASS_EVERY * 2)
    return session, job_id


def test_ci_failing_on_a_mac_jobs_pull_request_wakes_its_chat_which_replies_on_the_mac(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    browser: TestClient,
    route: str,
    github: FakeGitHub,
) -> None:
    with _mac_on_line(client, rpc, fake_openai) as mac:
        session, job_id = _mac_job_done(client, rpc, fake_openai, mac, github, "")
        fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": FIX}, "fix"))
        fake_openai.reply("CI failed on the login fix; I sent the fix to the job on your Mac.")

        deliver(browser, route, "check_run", check_run(MAC_PR), delivery="ci-mac")
        more = mac.next_ask()
        assert more["method"] == "coding.reply"
        assert (more["params"]["job_id"], more["params"]["prompt"]) == (job_id, FIX)
        mac.answer(more, working(job_id, restarted=True))
        rpc.events_until_complete(session_id=session)

    note = _note_with(fake_openai, "test_login_redirect")
    assert job_id in note and f"acme/private#{MAC_PR}" in note
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["where"], card["state"]) == ("mac", "working")


def test_ci_failing_on_the_pull_request_of_the_branch_a_mac_job_ended_on_wakes_its_chat(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    browser: TestClient,
    route: str,
    github: FakeGitHub,
) -> None:
    # A job may make or rename its branch, and Atlas pushes the one it ended on.
    with _mac_on_line(client, rpc, fake_openai) as mac:
        session, job_id = _mac_job_done(
            client, rpc, fake_openai, mac, github, "feature/csv-export", "feature/csv-export"
        )
        fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": FIX}, "fix"))
        fake_openai.reply("CI failed on the CSV export; I sent the fix to the job on your Mac.")

        deliver(browser, route, "check_run", check_run(MAC_PR), delivery="ci-mac-branch")
        more = mac.next_ask()
        assert more["method"] == "coding.reply"
        assert more["params"]["job_id"] == job_id
        mac.answer(more, working(job_id, restarted=True))
        rpc.events_until_complete(session_id=session)

    assert f"acme/private#{MAC_PR}" in _note_with(fake_openai, "test_login_redirect")


def test_a_mac_jobs_pull_request_whose_head_isnt_its_work_branch_wakes_nothing(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    browser: TestClient,
    route: str,
    github: FakeGitHub,
) -> None:
    with _mac_on_line(client, rpc, fake_openai) as mac:
        session, job_id = _mac_job_done(client, rpc, fake_openai, mac, github, "someone-else")
        # Not the job's, as GitHub says, so its news comes only as the user's Mac reads it.
        read = mac.next_ask()
        assert (read["method"], read["params"]) == ("coding.pull_request", {"job_id": job_id})
        mac.answer(read, {"job_id": job_id, "state": "open", "items": []})
        before = rpc.call("task.list", {"session_id": session})["tasks"]
        asked = len(fake_openai.requests)

        deliver(browser, route, "check_run", check_run(MAC_PR), delivery="ci-mac")

        assert _quiet(rpc, session) == before
        assert mac.asks_nothing_for(0.3), mac.strays
    assert len(fake_openai.requests) == asked


def test_the_jobs_card_shows_its_pull_request_as_github_says_it_moved(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    route: str,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    session, _ = _launched_and_done(fake_openai, rpc, fake_cloud_computer)

    def state() -> str:
        [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
        return str(card["pull_request"]["state"])

    def moved(action: str, delivery: str, **request: Any) -> None:
        body = {"action": action, "number": PR, "pull_request": {"number": PR, **request}}
        kept = deliver(browser, route, "pull_request", {**body, **_base()}, delivery=delivery)
        assert kept.json()["accepted"]

    assert state() == "open"
    moved("converted_to_draft", "p-1")
    assert state() == "draft"
    moved("ready_for_review", "p-2")
    assert state() == "open"
    moved("closed", "p-3", merged=True)
    assert state() == "merged"
    moved("reopened", "p-4")
    moved("closed", "p-5", merged=False)
    assert state() == "closed"
