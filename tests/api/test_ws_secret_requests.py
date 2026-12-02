"""The Secret request through the chat socket, Grok Bot's `secret-request`: a chat's run asks for a
secret for the cloud computer's commands with request_secret, and the card waits; the user's value
goes on its own request, is saved for every later command, and carries the chat on told only the
name; it reaches no model message, history, event, log line or plain file
(docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md)."""

import base64
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from atlas.harness.agent import Agent
from atlas.store import cloud_secrets
from atlas.store.db import connect
from atlas.tools import toolsets
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

VALUE = "sk_live_51HqSecretRequestValue77"
ASK: Json = {
    "name": "STRIPE_API_KEY",
    "label": "Stripe API key",
    "description": "To pull this month's invoices with Stripe's API.",
}


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch, fake_cloud_computer: FakeCloudComputer) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    name_cloud_computer()


def _asked(fake_openai: FakeOpenAI, rpc: Rpc, ask: Json = ASK) -> tuple[str, Json]:
    fake_openai.reply(ToolCall("RequestSecret", ask, call_id="secret"))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Pull this month's Stripe invoices")
    [asked] = [e["payload"]["request"] for e in events if e["type"] == "secret_request.card"]
    return session, asked


def _told(fake_openai: FakeOpenAI) -> str:
    users = [item for item in conversation(fake_openai.requests[-1]) if item.get("role") == "user"]
    return str(users[-1]["content"])


def test_a_secret_request_waits_and_submit_saves_it_for_every_command(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    session, asked = _asked(fake_openai, rpc)

    assert (asked["name"], asked["label"], asked["state"], asked["tool_call_id"]) == (
        "STRIPE_API_KEY",
        "Stripe API key",
        "waiting",
        "secret",
    )
    assert rpc.call("secret_request.list", {"session_id": session})["requests"] == [asked]
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")

    fake_openai.reply("Saved. Pulling the invoices now.")
    saved = rpc.call("secret_request.submit", {"request_id": asked["id"], "value": VALUE})
    events = rpc.events_until_complete(session_id=session)

    assert saved["request"]["state"] == "saved"
    assert "STRIPE_API_KEY" in _told(fake_openai)
    with connect() as database:
        assert cloud_secrets.environment(database) == {"STRIPE_API_KEY": VALUE}
    with pytest.raises(RpcError):
        rpc.call("secret_request.submit", {"request_id": asked["id"], "value": VALUE})
    history = rpc.call("session.history", {"session_id": session})
    stored = b"".join(path.read_bytes() for path in isolated_home.rglob("*") if path.is_file())
    for seen in (
        json.dumps(fake_openai.requests),
        json.dumps(events),
        json.dumps(rpc.received()),
        json.dumps(history),
        caplog.text,
        stored.decode(errors="replace"),
    ):
        assert VALUE not in seen


def test_a_failed_resume_leaves_the_secret_card_retryable(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    session, asked = _asked(fake_openai, rpc)
    answer = {"request_id": asked["id"], "value": VALUE}

    def fail_to_start(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Interrupted before the chat could resume")

    with monkeypatch.context() as patch:
        patch.setattr(Agent, "run", fail_to_start)
        with pytest.raises(RpcError, match="internal error"):
            rpc.call("secret_request.submit", answer)

    assert rpc.call("secret_request.list", {"session_id": session})["requests"] == [asked]
    assert rpc.call("secret.list")["secrets"] == []
    fake_openai.reply("Pulling the invoices now.")
    assert rpc.call("secret_request.submit", answer)["request"]["state"] == "saved"
    rpc.events_until_complete(session_id=session)


def test_dismiss_declines_and_the_chat_carries_on_without_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, asked = _asked(fake_openai, rpc)

    fake_openai.reply("Okay, I'll skip the invoices.")
    declined = rpc.call("secret_request.dismiss", {"request_id": asked["id"]})
    rpc.events_until_complete(session_id=session)

    assert declined["request"]["state"] == "declined"
    assert "dismissed" in _told(fake_openai)
    with connect() as database:
        assert cloud_secrets.listing(database) == []


def test_a_name_the_cloud_computer_sets_itself_gets_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("RequestSecret", {**ASK, "name": "PATH"}, call_id="secret"))
    fake_openai.reply("That name is taken; I'll ask under another.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Save my key")

    assert not [e for e in events if e["type"] == "secret_request.card"]
    outputs = [
        json.loads(item["output"])
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output"
    ]
    assert "set by the cloud computer itself" in outputs[-1]["error"]


def test_only_a_chat_asks_for_a_secret() -> None:
    assert "RequestSecret" in toolsets.TOOLSETS["chat"]
    for other in ("compose", "routine", "proactive", "child"):
        assert "RequestSecret" not in toolsets.TOOLSETS[other], other
