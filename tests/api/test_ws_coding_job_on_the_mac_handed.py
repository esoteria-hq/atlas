"""What a coding job on the user's Mac is handed with its launch and its follow-ups: the model the
user named, the values of the saved secrets it names (on Ask every time only after the user's yes,
and never a secret written in its prompt), and the files the user sent in the chat, while a
secrets file or more than the Mac takes is refused before anything starts. Launching a job on the
Mac, its end and reading its work are in `test_ws_coding_job_on_the_mac`."""

import base64
import json

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line
from tests.api.message_uploads import PIXEL, upload
from tests.api.own_coding_agents import switch_on
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide
from tests.api.test_ws_coding_job_on_the_mac import (
    ON_THE_MAC,
    ask,
    done,
    ended,
    launched_always,
    working,
)
from tests.api.test_ws_coding_jobs import coding_agent, output
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_a_mac_job_takes_the_model_the_user_named_and_their_named_secrets(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    rpc.call("secret.save", {"name": "STRIPE_TEST_KEY", "value": "sk_test_dana0123456789"})
    switch_on()
    claude = {**ON_THE_MAC, "agent": "claude_code", "model": "claude-opus-5-5"}
    atlas = {**ON_THE_MAC, "secret_names": ["STRIPE_TEST_KEY"]}
    with mac_on_the_line(client, "mac_commands") as mac:
        _, _, start = launched_always(client, rpc, fake_openai, mac, claude)
        assert (start["agent"], start["model"], start["secrets"]) == (
            "claude_code",
            "claude-opus-5-5",
            {},
        )

        session, job_id, start = launched_always(client, rpc, fake_openai, mac, atlas)
        assert start["model"] is None
        assert start["secrets"] == {"STRIPE_TEST_KEY": "sk_test_dana0123456789"}
        assert "sk_test_dana0123456789" not in json.dumps(output(fake_openai, "launch"))

        fake_openai.reply("Done.")
        ended(mac, done(job_id, pr_url=None))
        rpc.events_until_complete(session_id=session)
        more = {"action": "reply", "job_id": job_id, "prompt": "Charge a test card."}
        fake_openai.reply(coding_agent(more, "more"))
        fake_openai.reply("Sent.")
        rpc.call("prompt.submit", {"session_id": session, "text": "Now charge a test card"})
        reply = mac.next_ask()
        assert reply["method"] == "coding.reply"
        assert reply["params"]["secrets"] == {"STRIPE_TEST_KEY": "sk_test_dana0123456789"}
        mac.answer(reply, working(job_id, restarted=True))
        rpc.events_until_complete(session_id=session)


def test_ask_every_times_card_names_the_secrets_a_launch_hands_over_and_allow_sends_them(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A launch's secret_names are the names of the user's saved secrets, never their values: its
    card shows them, and the values go to the Mac only on the user's yes."""
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    rpc.call("secret.save", {"name": "STRIPE_TEST_KEY", "value": "sk_test_dana0123456789"})
    named = {**ON_THE_MAC, "secret_names": ["STRIPE_TEST_KEY"]}
    with mac_on_the_line(client, "mac_commands") as mac:
        ask(fake_openai, rpc, named, "Charge a test card on my Mac", "It needs your yes.")
        rpc.events_until_complete()
        [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]

        assert "sk_test_dana0123456789" not in json.dumps(card)
        assert mac.asks_nothing_for(0.3), mac.strays
        fake_openai.reply(ToolCall("SendToUser", {"content": "Started.", "end_turn": True}))
        decide(rpc, card, "approve")
        start = mac.next_ask()
        assert start["params"]["secrets"] == {"STRIPE_TEST_KEY": "sk_test_dana0123456789"}
        mac.answer(start, working(start["params"]["job_id"]))
        rpc.events_until_complete()


@pytest.mark.parametrize(
    ("prompt", "carded"),
    [
        ("Print the length of the secret: VERIFY_TEST_TOKEN, never its value.", True),
        ('Run it with API_KEY="$VERIFY_TEST_TOKEN" and commit.', True),
        ("Log in with password: hunter2hunter and commit.", False),
    ],
)
def test_a_prompt_naming_an_environment_variable_gets_its_card_and_a_secret_is_refused(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI, prompt: str, carded: bool
) -> None:
    """The name of a variable that holds a secret is no credential, so a launch naming one goes to
    its card; a secret's value written in the prompt is still refused."""
    with mac_on_the_line(client, "mac_commands"):
        ask(fake_openai, rpc, {**ON_THE_MAC, "prompt": prompt}, "Start it on my Mac", "Done.")
        rpc.events_until_complete()

    cards = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
    launched = output(fake_openai, "launch")
    assert len(cards) == (1 if carded else 0), launched
    assert ("Credentials cannot be included" in launched.get("error", "")) is not carded


def test_a_screenshot_and_a_file_the_user_sent_in_the_chat_reach_the_job_on_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = rpc.call("session.create")["session_id"]
    shot = upload(rpc, session, "broken-login.png", PIXEL, "image/png")
    log = upload(rpc, session, "console.log", b"TypeError: cookie is undefined\n", "text/plain")
    launch = {
        **ON_THE_MAC,
        "images": [{"message_file_id": shot}],
        "files": [{"message_file_id": log}],
    }
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        fake_openai.reply(coding_agent(launch))
        fake_openai.reply("On it, on your Mac, with your screenshot.")
        params = {"session_id": session, "text": "Fix this on my Mac", "file_ids": [shot, log]}
        assert rpc.call("prompt.submit", params)["status"] == "streaming"
        start = mac.next_ask()
        job_id = start["params"]["job_id"]
        mac.answer(start, working(job_id))
        rpc.events_until_complete(session_id=session)

        # Each goes with the start, to land in the job's folder on the Mac.
        assert start["params"]["attachments"] == [
            {"name": "broken-login.png", "data": base64.b64encode(PIXEL).decode(), "image": True},
            {
                "name": "console.log",
                "data": base64.b64encode(b"TypeError: cookie is undefined\n").decode(),
                "image": False,
            },
        ]
        assert output(fake_openai, "launch")["job_id"] == job_id

        fake_openai.reply("Done; the branch is pushed.")
        ended(mac, done(job_id, pr_url=None))
        rpc.events_until_complete(session_id=session)

        # A follow-up carries its file too.
        follow_up = {"action": "reply", "job_id": job_id, "prompt": "And this one"}
        fake_openai.reply(coding_agent({**follow_up, "files": [{"message_file_id": log}]}, "more"))
        fake_openai.reply("Sent it the log again.")
        rpc.call("prompt.submit", {"session_id": session, "text": "Here it is again"})
        more = mac.next_ask()
        assert more["method"] == "coding.reply"
        [again] = more["params"]["attachments"]
        assert (again["name"], again["image"]) == ("console.log", False)
        mac.answer(more, working(job_id, restarted=True))
        rpc.events_until_complete(session_id=session)


@pytest.mark.parametrize(
    ("name", "size", "why"),
    [(".env", 20, ".env-style"), ("dump.sql", 13_000_000, "12 MB")],
)
def test_a_secrets_file_or_too_much_for_the_mac_is_refused_and_nothing_starts(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    name: str,
    size: int,
    why: str,
) -> None:
    fake_cloud_computer.file(f"~/chats/Site/{name}", b"x" * size)
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        launch = {**ON_THE_MAC, "files": [f"~/chats/Site/{name}"]}
        ask(fake_openai, rpc, launch, "Fix the login loop on my Mac", "I couldn't hand it over.")
        rpc.events_until_complete()

        assert mac.asks_nothing_for(0.3), mac.strays
    assert why in output(fake_openai, "launch")["error"]
