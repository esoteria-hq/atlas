"""The user's Codex doing a coding job, through the chat socket: the first time a job names it,
Atlas asks in the chat where it should run (the cloud computer, or the Mac, which
`test_ws_coding_job_on_the_mac` covers) and remembers the answer. On the cloud computer the user
signs in to Codex there once, by the device sign-in Atlas starts (a link and a one-time code shown
in the chat, the sign-in kept on the machine), or gives an OpenAI API key through the private form
for secrets, which goes to the job as a command secret and never reaches the model. "Always use my
Codex" makes it the default. Codex not signed in fails its job in words that offer the sign-in or
Atlas's coding agent; its card says "Codex", and its model calls never go through Atlas's relay."""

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
from tests.fakes.fake_cloud_computer import CODEX_SIGN_IN, FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note

type Json = dict[str, Any]

KEY = "sk-proj-dana-own-openai-key-0123456789abcdef"
CODEX: Json = {**LAUNCH, "agent": "codex"}
DEVICE = (
    "Welcome to Codex [v\x1b[90m0.167.0\x1b[0m]\n\n"
    "1. Open this link in your browser and sign in to your account\n"
    "   \x1b[94mhttps://auth.openai.com/codex/device\x1b[0m\n\n"
    "2. Enter this one-time code \x1b[90m(expires in 15 minutes)\x1b[0m\n"
    "   \x1b[94mK7QP-3XWRT\x1b[0m\n"
)


@pytest.fixture(autouse=True)
def own_coding_agents_on() -> None:
    switch_on()


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture(autouse=True)
def quick_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    import atlas.tools.coding_agent_sign_in as sign_in

    monkeypatch.setattr(sign_in, "LOOK_AGAIN_S", 0.01)


def _starts(fake_cloud_computer: FakeCloudComputer) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]


def _launch(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json, said: str) -> tuple[str, Json]:
    fake_openai.reply(coding_agent(arguments))
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, said)
    return session, output(fake_openai, "launch")


def _on_the_cloud_computer() -> None:
    with connect() as database:
        coding_agent_choices.remember_place(database, "codex", "cloud_computer", now=1.0)


def test_the_first_job_asks_where_then_runs_there_on_codexs_kept_sign_in(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply(coding_agent(CODEX))
    fake_openai.reply("Should your Codex run on Atlas's cloud computer or on your Mac?")
    session = rpc.call("session.create")["session_id"]

    asked = rpc.submit(session, "Use my Codex to fix the login loop in our site")

    told = output(fake_openai, "launch")
    assert told["needs"] == "where"
    assert "sign in to Codex there once" in told["message"] and "Mac" in told["message"]
    assert asked[-1]["payload"]["text"].startswith("Should your Codex run")
    assert _starts(fake_cloud_computer) == []

    fake_openai.reply(coding_agent({**CODEX, "where": "cloud_computer"}, call_id="where"))
    fake_openai.reply("Your Codex is on the login fix.")
    rpc.submit(session, "On the cloud computer")

    started = output(fake_openai, "where")
    assert started["agent"] == "Codex"
    [start] = _starts(fake_cloud_computer)
    assert start["agent"] == "codex"
    # Its model calls are OpenAI's, under the user's own sign-in: no relay, no token for it.
    assert "model_relay" not in start
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert (card["agent"], card["where"]) == ("Codex", "cloud_computer")

    # Remembered: the next job with the user's Codex goes straight there.
    _, again = _launch(fake_openai, rpc, CODEX, "Use my Codex to add a footer")
    assert again["agent"] == "Codex"
    assert len(_starts(fake_cloud_computer)) == 2


def test_not_signed_in_offers_the_device_sign_in_which_shows_the_link_and_code(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _on_the_cloud_computer()
    session, launched = _launch(fake_openai, rpc, CODEX, "Use my Codex to fix it")

    fake_openai.reply("Codex isn't signed in there. Shall I start the sign-in?")
    fake_cloud_computer.fail_coding_job(
        launched["job_id"],
        error="Codex isn't signed in on the cloud computer.",
        trouble="not_signed_in",
    )
    rpc.events_until_complete(session_id=session)
    note = task_note(fake_openai.requests[-1])
    assert "Codex isn't signed in on the cloud computer" in note
    assert "action sign_in" in note and "OPENAI_API_KEY" in note
    assert "offer to hand the job to Atlas's coding agent" in note

    fake_cloud_computer.background_command(CODEX_SIGN_IN, output=DEVICE)
    fake_openai.reply(coding_agent({"action": "sign_in", "agent": "codex"}, call_id="sign-in"))
    signing = "Open https://auth.openai.com/codex/device and enter K7QP-3XWRT."
    # Closing words in a chat with a job, in a turn that worked on none, are reminded to go by
    # a send of the run's own (`undelivered_reply.ITS_JOBS`).
    fake_openai.reply(signing)
    fake_openai.reply(ToolCall("SendToUser", {"content": signing, "end_turn": True}))
    shown = rpc.submit(session, "Yes, sign me in")

    signing_in = output(fake_openai, "sign-in")
    assert signing_in["url"] == "https://auth.openai.com/codex/device"
    assert signing_in["code"] == "K7QP-3XWRT"
    assert "15 minutes" in signing_in["message"]
    [asked] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/sign-in"]
    assert asked["agent"] == "codex"
    assert shown[-1]["payload"]["text"].endswith("enter K7QP-3XWRT.")

    # Once the user enters the code, the sign-in's end wakes the run, which launches again.
    fake_openai.reply(coding_agent(CODEX, call_id="again"))
    fake_openai.reply("You're signed in; Codex is on it.")
    fake_cloud_computer.end_command(
        CODEX_SIGN_IN, exit_code=0, output=DEVICE + "Successfully logged in\n"
    )
    rpc.events_until_complete(session_id=session)
    assert "Successfully logged in" in task_note(fake_openai.requests[-2])
    assert output(fake_openai, "again")["agent"] == "Codex"


def test_an_openai_api_key_goes_to_the_job_through_the_private_form_out_of_the_models_sight(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _on_the_cloud_computer()
    fake_openai.reply(
        ToolCall(
            "RequestSecret",
            {"name": "OPENAI_API_KEY", "label": "OpenAI API key", "description": "For Codex."},
            call_id="secret",
        )
    )
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Use my Codex with my OpenAI API key")
    [request] = [e["payload"]["request"] for e in events if e["type"] == "secret_request.card"]

    fake_openai.reply(coding_agent(CODEX, call_id="keyed"))
    fake_openai.reply("Your Codex is on it.")
    rpc.call("secret_request.submit", {"request_id": request["id"], "value": KEY})
    carried = rpc.events_until_complete(session_id=session)

    [start] = _starts(fake_cloud_computer)
    assert start["secrets"]["OPENAI_API_KEY"] == KEY
    more = {"action": "reply", "job_id": output(fake_openai, "keyed")["job_id"], "prompt": "More"}
    fake_openai.reply(coding_agent(more, call_id="more"))
    fake_openai.reply("Sent.")
    replied = rpc.submit(session, "Also the footer")
    [reply] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"]
    assert reply["secrets"]["OPENAI_API_KEY"] == KEY
    # Only Atlas's coding agent's model calls go through the relay: no token for this follow-up.
    assert "model_relay" not in reply
    for seen in (fake_openai.requests, events, carried, replied, rpc.received()):
        assert KEY not in json.dumps(seen)


def test_always_use_my_codex_makes_it_the_default_and_a_refused_key_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply(
        coding_agent(
            {"action": "choose", "agent": "codex", "default": True, "where": "cloud_computer"}
        )
    )
    fake_openai.reply("From now on your Codex takes your coding jobs.")
    rpc.submit(rpc.call("session.create")["session_id"], "Always use my Codex, on the cloud")
    chose = output(fake_openai, "launch")
    assert chose["default"] == "codex"
    assert "runs on the cloud computer" in chose["message"]

    session, launched = _launch(fake_openai, rpc, LAUNCH, "Fix the login loop")
    assert _starts(fake_cloud_computer)[-1]["agent"] == "codex"
    assert launched["agent"] == "Codex"

    fake_openai.reply("OpenAI refused your key; shall Atlas's coding agent take it?")
    fake_cloud_computer.fail_coding_job(
        launched["job_id"], error="unexpected status 401 Unauthorized", trouble="bad_key"
    )
    rpc.events_until_complete(session_id=session)
    note = task_note(fake_openai.requests[-1])
    assert "OpenAI refused the user's OpenAI API key" in note
    assert "offer to hand the job to Atlas's coding agent" in note


def test_a_codex_job_done_pushes_its_work_branch_as_atlass_coding_agents_does(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _on_the_cloud_computer()
    session, launched = _launch(fake_openai, rpc, CODEX, "Use my Codex to fix it")
    job_id = launched["job_id"]

    fake_openai.reply("Your Codex fixed the login loop.")
    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "ok\n"}, "Fix the loop")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed the redirect loop.")
    rpc.events_until_complete(session_id=session)

    note = task_note(fake_openai.requests[-1])
    assert "Fix the loop" in note
    assert "https://github.com/acme/private/pull/" in note
