"""A coding job followed up, read back and handed files:
`reply` sends more work to the same job so it keeps its branch, queued after its current turn
or, with `interrupt`, ending it; the follow-up's end wakes the run as a launch's does, with the
second result, and the same pull request is updated. `dump` writes the job's whole transcript to
a file on the cloud computer, and a finished job's transcript is written already. Screenshots and
files on the cloud computer reach the coding agent on a launch and on a reply, within their
limits."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from tests.api import picked_repository
from tests.api.cloud_computers import name_cloud_computer
from tests.api.message_uploads import PIXEL, upload
from tests.api.picked_repository import commit
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_coding_jobs import RELAY, coding_agent, output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI, conversation, task_note
from tests.fakes.reviewer import blocked, proposed, review, reviewed

type Json = dict[str, Any]

github = picked_repository.github
fake_providers = picked_repository.fake_providers
picked = picked_repository.picked

FIX = "The login page loops back to itself after a correct password. Find the cause and fix it."
LAUNCH: Json = {"action": "launch", "prompt": FIX, "repo": "acme/private", "title": "Fix the login"}
MOBILE = "Also fix the mobile layout: the login button falls off the screen below 400px."
URL = "https://github.com/acme/private/pull/9"


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def _launched(fake_openai: FakeOpenAI, rpc: Rpc, launch: Json = LAUNCH) -> tuple[str, str]:
    fake_openai.reply(coding_agent(launch))
    fake_openai.reply("On the login fix now.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in acme/private")
    launched = output(fake_openai, "launch")
    assert "job_id" in launched, launched
    return session, launched["job_id"]


def relay_status(browser: TestClient, token: str) -> int:
    """How the model relay answers a coding job's call with `token`."""
    return browser.post(
        f"/model-relay/{config.profile_name()}/v1/responses",
        json={"model": "coding", "input": [], "stream": True},
        headers={"Authorization": f"Bearer {token}"},
    ).status_code


def _requests(fake_cloud_computer: FakeCloudComputer, path: str) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == path]


def _tool_output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    """The output of `call_id` in whichever request of the run it was sent."""
    return next(
        json.loads(item["output"])
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("type") == "function_call_output" and item.get("call_id") == call_id
    )


def _card(rpc: Rpc, session: str) -> Json:
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    return card


def test_a_follow_up_after_the_end_wakes_the_run_with_its_result_and_updates_the_same_pull_request(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    session, job_id = _launched(fake_openai, rpc)
    checkout = fake_cloud_computer.coding_checkout(job_id)
    commit(checkout, {"login.py": "set_cookie()\n"}, "Set the cookie first")
    fake_openai.reply("The login fix is done; its pull request is open.")
    fake_cloud_computer.finish_coding_job(job_id, summary="The cookie is set first now.")
    rpc.events_until_complete(session_id=session)
    launch_token = _requests(fake_cloud_computer, "/coding/start")[0]["model_relay"]["token"]
    [launching] = rpc.call("task.list", {"session_id": session})["tasks"]

    fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": MOBILE}, "more"))
    fake_openai.reply("I've sent the mobile layout over too.")
    rpc.submit(session, "Also fix the mobile layout")

    replied = output(fake_openai, "more")
    assert (replied["job_id"], replied["state"]) == (job_id, "working")
    [sent] = _requests(fake_cloud_computer, "/coding/reply")
    assert (sent["text"], sent["mode"]) == (MOBILE, "queue")
    # The later turn of the chat takes the job over, with a token of its own.
    assert sent["from_task_id"] == launching["id"]
    assert sent["task_id"] != launching["id"]
    assert sent["model_relay"]["token"] != launch_token
    assert relay_status(browser, launch_token) == 401
    replying = next(
        t
        for t in rpc.call("task.list", {"session_id": session})["tasks"]
        if t["id"] == sent["task_id"]
    )
    assert (replying["status"], replying["wait_reason"]) == ("waiting", "coding-job")
    assert _card(rpc, session)["state"] == "working"

    tip = commit(checkout, {"login.css": "button { max-width: 100%; }\n"}, "Keep the button on")
    fake_openai.reply("The mobile layout is fixed too, on the same pull request.")
    fake_cloud_computer.finish_coding_job(job_id, summary="The button wraps below 400px now.")
    told = rpc.events_until_complete(session_id=session)

    assert (
        told[-1]["payload"]["text"] == "The mobile layout is fixed too, on the same pull request."
    )
    note = task_note(fake_openai.requests[-1])
    assert "The button wraps below 400px now." in note
    assert "Keep the button on" in note
    assert f"Pull request: {URL}" in note
    assert github.git.tip(f"atlas/{job_id}") == tip
    assert github.pr is not None
    assert "The button wraps below 400px now." in github.pr["body"]
    opened = [r for r in github.requests if r.method == "POST" and r.url.path.endswith("/pulls")]
    assert len(opened) == 1
    assert github.git.services.count("git-receive-pack") == 2
    assert relay_status(browser, sent["model_relay"]["token"]) == 401
    card = _card(rpc, session)
    assert (card["state"], card["pull_request"]["url"]) == ("done", URL)


def test_an_interrupting_follow_up_ends_the_jobs_current_turn_first(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _launched(fake_openai, rpc)
    instead = "Stop that and only fix the login button's colour."
    queued = {"action": "reply", "job_id": job_id, "prompt": "Then tidy the CSS."}
    interrupting = {"action": "reply", "job_id": job_id, "prompt": instead, "interrupt": True}
    fake_openai.reply(coding_agent(queued, "queued"), coding_agent(interrupting, "instead"))
    fake_openai.reply(coding_agent({"action": "dump", "job_id": job_id}, "dump"))
    fake_openai.reply("I stopped what it was doing and sent the colour fix instead.")

    rpc.submit(session, "Tidy the CSS after. Actually no, stop that and just fix the colour")

    first, second = _requests(fake_cloud_computer, "/coding/reply")
    assert (first["mode"], second["mode"]) == ("queue", "interrupt")
    # Both went to the job's own turn: the run that launched it is the one still waiting on it.
    assert "from_task_id" not in first
    said = fake_cloud_computer.content(output(fake_openai, "dump")["path"])
    assert said is not None
    lines = [json.loads(line) for line in said.decode().splitlines()]
    assert [line["role"] for line in lines] == ["user", "assistant", "user", "user"]
    assert lines[1]["error"] == "MessageAbortedError"
    assert lines[-1]["text"] == instead
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "coding-job")


def test_dump_writes_the_transcript_and_a_finished_jobs_is_written_already(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _launched(fake_openai, rpc)
    path = f"~/coding-jobs/{job_id}.transcript.jsonl"
    fake_openai.reply(coding_agent({"action": "dump", "job_id": job_id}, "dump"))
    fake_openai.reply("It's still reading the login code.")
    rpc.submit(session, "What is the coding job doing?")

    dumped = output(fake_openai, "dump")
    assert dumped["path"] == path
    # Only the read tools may read it: Shell in the jobs' folder is refused, and the cloud run
    # spent 3 refused Shell calls following "or Shell" here (run 2026-11-12-21-48-16-18994).
    assert "Read" in dumped["message"] and "Shell" not in dumped["message"]
    # How to read it is the cloud computer's own: SearchFiles reaches it, its last line the end.
    assert "SearchFiles" in dumped["message"] and "negative offset" in dumped["message"]
    said = fake_cloud_computer.content(path)
    assert said is not None
    assert json.loads(said.decode().splitlines()[0])["text"].startswith(FIX)
    assert dumped["bytes"] == len(said)

    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Fix it")
    fake_openai.reply("Done.")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed the redirect.")
    rpc.events_until_complete(session_id=session)

    assert f"Transcript: {path}" in task_note(fake_openai.requests[-1])
    fake_openai.reply(coding_agent({"action": "dump", "job_id": job_id}, "again"))
    fake_openai.reply("Its whole transcript is in the file.")
    asked = len(_requests(fake_cloud_computer, "/coding/dump"))
    rpc.submit(session, "Show me everything it did")
    again = output(fake_openai, "again")
    assert again["path"] == path
    assert "Read" in again["message"] and "Shell" not in again["message"]
    # Written when it ended: nothing more to ask the cloud computer.
    assert len(_requests(fake_cloud_computer, "/coding/dump")) == asked
    last = json.loads((fake_cloud_computer.content(path) or b"").decode().splitlines()[-1])
    assert last["text"] == "Fixed the redirect."


PNG = bytes.fromhex("89504e470d0a1a0a") + b"\0" * 32


def test_an_image_and_a_file_reach_the_coding_agent_on_a_launch_and_a_reply(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_cloud_computer.file("~/downloads/mock.png", PNG)
    fake_cloud_computer.file("~/chats/Site/spec.md", b"# The login page\n")
    launch = {
        **LAUNCH,
        "images": [{"url": "file:///data/home/downloads/mock.png"}],
        "files": ["~/chats/Site/spec.md"],
    }
    session, job_id = _launched(fake_openai, rpc, launch)

    [start] = _requests(fake_cloud_computer, "/coding/start")
    assert (start["images"], start["files"]) == (
        ["/data/home/downloads/mock.png"],
        ["~/chats/Site/spec.md"],
    )
    shown, kept = fake_cloud_computer.coding_attachments[job_id]
    assert (shown["name"], shown["image"], shown["content"]) == ("mock.png", "image/png", PNG)
    assert (kept["name"], kept["image"]) == ("spec.md", None)

    fake_cloud_computer.file("~/downloads/narrow.png", PNG)
    follow_up = {
        "action": "reply",
        "job_id": job_id,
        "prompt": MOBILE,
        "images": ["/data/home/downloads/narrow.png"],
    }
    fake_openai.reply(coding_agent(follow_up, "more"))
    fake_openai.reply("Sent the screenshot too.")
    rpc.submit(session, "Here's how it looks on my phone")

    assert fake_cloud_computer.coding_attachments[job_id][-1]["name"] == "narrow.png"


def test_a_screenshot_the_user_sent_in_the_chat_reaches_the_coding_agent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session = rpc.call("session.create")["session_id"]
    shot = upload(rpc, session, "broken-login.png", PIXEL, "image/png")
    log = upload(rpc, session, "console.log", b"TypeError: cookie is undefined\n", "text/plain")
    launch = {
        **LAUNCH,
        "images": [{"message_file_id": shot}],
        "files": [{"message_file_id": log}],
    }
    fake_openai.reply(coding_agent(launch))
    fake_openai.reply("A coding job is on it, with your screenshot.")
    params = {"session_id": session, "text": "Fix this login bug", "file_ids": [shot, log]}
    assert rpc.call("prompt.submit", params)["status"] == "streaming"
    rpc.events_until_complete(session_id=session)

    job_id = output(fake_openai, "launch")["job_id"]
    shown, kept = fake_cloud_computer.coding_attachments[job_id]
    assert (shown["name"], shown["image"], shown["content"]) == (
        "broken-login.png",
        "image/png",
        PIXEL,
    )
    assert (kept["name"], kept["content"]) == ("console.log", b"TypeError: cookie is undefined\n")


@pytest.mark.parametrize(
    ("name", "size", "why"),
    [(".env", 20, ".env-style"), ("dump.sql", 25_000_001, "25 MB")],
)
def test_a_secrets_file_or_one_too_big_is_refused_and_no_job_starts(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    name: str,
    size: int,
    why: str,
) -> None:
    fake_cloud_computer.file(f"~/chats/Site/{name}", b"x" * size)
    launch = {**LAUNCH, "files": [f"~/chats/Site/{name}"]}
    fake_openai.reply(coding_agent(launch), coding_agent({"action": "list"}, "list"))
    fake_openai.reply("I couldn't hand that file over.")

    rpc.submit(rpc.call("session.create")["session_id"], "Fix the login loop, here's the file")

    assert why in output(fake_openai, "launch")["error"]
    assert output(fake_openai, "list")["jobs"] == []
    assert not fake_cloud_computer.coding_jobs


BLOCK = "This sends more work to a coding job nobody asked for. That needs approval."


def test_a_follow_up_auto_review_blocks_sends_nothing_and_its_retry_brings_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _launched(fake_openai, rpc)
    review(fake_openai, blocked(BLOCK, None))
    more = {"action": "reply", "job_id": job_id, "prompt": MOBILE}
    retry = {**more, "request_approval": True, "block_reason": BLOCK}
    fake_openai.reply(coding_agent(more, "first"))
    fake_openai.reply(coding_agent(retry, "retry"))
    fake_openai.reply("Sending that to the coding job needs your approval first.")

    events = rpc.submit(session, "Rewrite the whole site in Rust too")

    asked = reviewed(fake_openai)[-1]
    call = proposed(asked)
    assert (call["tool"], call["arguments"]["action"]) == ("CodingAgent", "reply")
    assert _tool_output(fake_openai, "first")["category"] == "auto_review_blocked"
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert (card["kind"], card["status"]) == ("auto_review.action", "pending")
    assert not _requests(fake_cloud_computer, "/coding/reply")

    fake_openai.reply("Sent it to the coding job.")
    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = _requests(fake_cloud_computer, "/coding/reply")
    assert sent["text"] == MOBILE
