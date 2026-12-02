"""The user's own coding agent on the cloud computer is given only its own secrets: its key and the
base address it reads, with the start and with each follow-up. Every other secret the user saved
for their commands (a GitHub token among them) stays on the server."""

import base64
from typing import Any

import pytest

from atlas.coding_agent_kinds import UsersAgent
from atlas.store import coding_agent_choices
from atlas.store.db import connect
from tests.api.own_coding_agents import switch_on
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_jobs import LAUNCH, coding_agent, output
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

OWN: dict[UsersAgent, dict[str, str]] = {
    "claude_code": {
        "ANTHROPIC_API_KEY": "sk-ant-dana-0123456789",
        "ANTHROPIC_BASE_URL": "https://a",
    },
    "codex": {"OPENAI_API_KEY": "sk-proj-dana-0123456789", "OPENAI_BASE_URL": "https://o"},
}
UNRELATED = {"GH_TOKEN": "ghp_dana0123456789", "STRIPE_API_KEY": "sk_live_dana0123456789"}


@pytest.fixture(autouse=True)
def own_coding_agents_on() -> None:
    switch_on()


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.mark.parametrize("agent", ["claude_code", "codex"])
def test_the_users_coding_agent_gets_its_own_secrets_and_no_other(
    agent: UsersAgent, fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    saved = {**OWN["claude_code"], **OWN["codex"], **UNRELATED}
    for name, value in saved.items():
        rpc.call("secret.save", {"name": name, "value": value})
    with connect() as database:
        coding_agent_choices.remember_place(database, agent, "cloud_computer", now=1.0)
    fake_openai.reply(coding_agent({**LAUNCH, "agent": agent}))
    fake_openai.reply("On it.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Use my coding agent to fix the login loop")
    more = {"action": "reply", "job_id": output(fake_openai, "launch")["job_id"], "prompt": "More"}
    fake_openai.reply(coding_agent(more, call_id="more"))
    fake_openai.reply("Sent.")
    rpc.submit(session, "Also the footer")

    sent = {r.path: r.body for r in fake_cloud_computer.requests}
    assert sent["/coding/start"]["secrets"] == OWN[agent]
    assert sent["/coding/reply"]["secrets"] == OWN[agent]
