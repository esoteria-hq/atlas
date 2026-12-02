"""The user's Claude Code doing a coding job, through the chat socket: the first time a job names
it, Atlas asks in the chat where it should run (the cloud computer, or the Mac, which
`test_ws_coding_job_on_the_mac` covers) and remembers the answer; on the cloud computer the user's
Claude API key comes through the private form for secrets and goes to the job as a command
secret, never reaching the model.
"Use my Claude Code" is that job's alone; "always use my Claude Code" makes it the default until
the user says otherwise. Claude Code that can't work (a refused key, no sign-in, no install)
fails its job in words that offer Atlas's coding agent, and its card says "Claude Code"."""

import base64
import json
from typing import Any

import pytest

from atlas.store import coding_agent_choices
from atlas.store.db import connect
from tests.api.own_coding_agents import switch_on
from tests.api.picked_repository import commit
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_jobs import LAUNCH, coding_agent, output
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note

type Json = dict[str, Any]

KEY = "sk-ant-api03-dana-own-claude-key-0123456789abcdef"
CLAUDE: Json = {**LAUNCH, "agent": "claude_code"}


@pytest.fixture(autouse=True)
def own_coding_agents_on() -> None:
    switch_on()


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


def _starts(fake_cloud_computer: FakeCloudComputer) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]


def _launch(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, said: str) -> tuple[str, Json]:
    """A chat whose run launches with `arguments` and answers; its session and the launch's
    output."""
    fake_openai.reply(coding_agent(arguments))
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, said)
    return session, output(fake_openai, "launch")


def _key_saved(rpc: Rpc) -> None:
    rpc.call("secret.save", {"name": "ANTHROPIC_API_KEY", "value": KEY})


def test_the_first_job_asks_where_then_takes_the_key_through_the_private_form(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply(coding_agent(CLAUDE))
    fake_openai.reply("Should your Claude Code run on Atlas's cloud computer or on your Mac?")
    session = rpc.call("session.create")["session_id"]

    asked = rpc.submit(session, "Use my Claude Code to fix the login loop in our site")

    told = output(fake_openai, "launch")
    assert told["needs"] == "where"
    assert "Claude Pro or Max" in told["message"] and "Mac" in told["message"]
    assert asked[-1]["payload"]["text"].startswith("Should your Claude Code run")
    assert _starts(fake_cloud_computer) == []

    # The answer: the cloud computer. Without the key saved, the run asks for it on the form.
    fake_openai.reply(coding_agent({**CLAUDE, "where": "cloud_computer"}, call_id="where"))
    fake_openai.reply(
        ToolCall(
            "RequestSecret",
            {"name": "ANTHROPIC_API_KEY", "label": "Claude API key", "description": "For jobs."},
            call_id="secret",
        )
    )
    events = rpc.submit(session, "On the cloud computer")
    no_key = output(fake_openai, "where")
    assert "RequestSecret" in no_key["error"] and "never in the chat" in no_key["error"]
    [request] = [e["payload"]["request"] for e in events if e["type"] == "secret_request.card"]

    fake_openai.reply(coding_agent(CLAUDE, call_id="keyed"))
    fake_openai.reply("Your Claude Code is on the login fix.")
    rpc.call("secret_request.submit", {"request_id": request["id"], "value": KEY})
    carried = rpc.events_until_complete(session_id=session)

    started = output(fake_openai, "keyed")
    assert started["agent"] == "Claude Code"
    [start] = _starts(fake_cloud_computer)
    assert start["agent"] == "claude_code"
    assert start["secrets"]["ANTHROPIC_API_KEY"] == KEY
    # Its model calls are Anthropic's under the user's key, never the relay's.
    assert "model_relay" not in start
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["agent"], card["where"]) == ("Claude Code", "cloud_computer")
    for seen in (fake_openai.requests, events, carried, rpc.received()):
        assert KEY not in json.dumps(seen)

    # Remembered: the next job with the user's Claude Code goes straight there.
    _, again = _launch(fake_openai, rpc, CLAUDE, "Use my Claude Code to add a footer")
    assert again["agent"] == "Claude Code"
    assert len(_starts(fake_cloud_computer)) == 2


def test_use_my_claude_code_is_that_jobs_alone_and_always_makes_it_the_default(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _key_saved(rpc)
    _launch(fake_openai, rpc, {**CLAUDE, "where": "cloud_computer"}, "Use my Claude Code for it")
    _launch(fake_openai, rpc, LAUNCH, "Fix the login loop")

    once, after = _starts(fake_cloud_computer)
    assert once["agent"] == "claude_code"
    assert "agent" not in after and after["model_relay"]

    fake_openai.reply(coding_agent({"action": "choose", "agent": "claude_code", "default": True}))
    fake_openai.reply("From now on your Claude Code takes your coding jobs.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Always use my Claude Code")
    chose = output(fake_openai, "launch")
    assert chose["default"] == "claude_code"
    _launch(fake_openai, rpc, LAUNCH, "Fix the login loop again")
    assert _starts(fake_cloud_computer)[-1]["agent"] == "claude_code"

    fake_openai.reply(coding_agent({"action": "choose", "agent": "atlas", "default": True}))
    fake_openai.reply("Atlas's coding agent takes them again.")
    rpc.submit(rpc.call("session.create")["session_id"], "Go back to Atlas's coding agent")
    _launch(fake_openai, rpc, LAUNCH, "And the footer")
    assert "agent" not in _starts(fake_cloud_computer)[-1]
    with connect() as database:
        assert coding_agent_choices.read(database).default == "atlas"


@pytest.mark.parametrize(
    ("trouble", "words"),
    [
        ("bad_key", "Anthropic refused the user's Claude API key"),
        ("not_signed_in", "Claude Code isn't signed in on the cloud computer"),
        ("not_installed", "Claude Code couldn't be installed on the cloud computer"),
    ],
)
def test_claude_code_that_cant_work_is_said_plainly_offering_atlass_coding_agent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    trouble: str,
    words: str,
) -> None:
    _key_saved(rpc)
    session, launched = _launch(
        fake_openai, rpc, {**CLAUDE, "where": "cloud_computer"}, "Use my Claude Code to fix it"
    )

    fake_openai.reply("Your Claude Code couldn't work; shall Atlas's coding agent take it?")
    fake_cloud_computer.fail_coding_job(
        launched["job_id"], error="Invalid API key · Fix external API key", trouble=trouble
    )
    told = rpc.events_until_complete(session_id=session)

    note = task_note(fake_openai.requests[-1])
    assert words in note
    assert "offer to hand the job to Atlas's coding agent" in note
    assert told[-1]["payload"]["text"].startswith("Your Claude Code couldn't work")
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["agent"], card["state"]) == ("Claude Code", "failed")


def test_a_follow_up_to_claude_code_carries_the_users_key_again_out_of_the_models_sight(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _key_saved(rpc)
    session, launched = _launch(
        fake_openai, rpc, {**CLAUDE, "where": "cloud_computer"}, "Use my Claude Code to fix it"
    )

    more = {"action": "reply", "job_id": launched["job_id"], "prompt": "Also the footer."}
    fake_openai.reply(coding_agent(more, call_id="more"))
    fake_openai.reply("Sent your Claude Code the footer too.")
    events = rpc.submit(session, "Also fix the footer")

    [reply] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"]
    assert reply["secrets"]["ANTHROPIC_API_KEY"] == KEY
    # Only Atlas's coding agent's model calls go through the relay: no token for this follow-up.
    assert "model_relay" not in reply
    assert output(fake_openai, "more")["agent"] == "Claude Code"
    for seen in (fake_openai.requests, events, rpc.received()):
        assert KEY not in json.dumps(seen)


def test_a_claude_code_job_done_pushes_its_work_branch_as_atlass_coding_agents_does(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    _key_saved(rpc)
    session, launched = _launch(
        fake_openai, rpc, {**CLAUDE, "where": "cloud_computer"}, "Use my Claude Code to fix it"
    )
    job_id = launched["job_id"]

    fake_openai.reply("Your Claude Code fixed the login loop.")
    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "ok\n"}, "Fix the loop")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed the redirect loop.")
    rpc.events_until_complete(session_id=session)

    note = task_note(fake_openai.requests[-1])
    assert "Fix the loop" in note
    assert "https://github.com/acme/private/pull/" in note
    # Its pull request credits the user's Claude Code, which did the work.
    assert github.pr is not None
    assert github.pr["body"].endswith(f"Made by Claude Code (coding job {job_id}).")
