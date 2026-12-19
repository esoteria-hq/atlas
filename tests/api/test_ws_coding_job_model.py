"""The model a coding job on the user's Mac thinks with, as the user's chats do."""

import base64
import json
import time
from collections.abc import Iterator
from contextlib import closing
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from atlas import config
from atlas.harness import own_model
from atlas.harness.subscription_choice import CODING_NEEDS_A_KEY
from atlas.store import model_keys
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_ws_claude_subscription import fake_claude as fake_claude
from tests.fakes.fake_claude import FakeClaude, Step, Use, reviewing
from tests.fakes.fake_model_providers import FakeProviders, ToolUse
from tests.fakes.reviewer import ANSWER_TOOL, allowed

LAUNCH = {
    "action": "launch",
    "prompt": "Build a small tool that renames my photos by date.",
    "new_repo": True,
    "where": "mac",
}


@pytest.fixture
def on_the_claude_plan(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("OPENAI_API_KEY", "MOONSHOT_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    config.save_line("model", "claude-subscription")
    yield


def test_a_launch_says_a_coding_job_needs_a_key_and_nothing_starts(
    on_the_claude_plan: None, fake_claude: FakeClaude
) -> None:
    from atlas.api.app import create_app

    fake_claude.fallback(json.dumps(allowed().arguments), when=reviewing)
    fake_claude.turn(
        Step(
            Use(
                "mcp__atlas__CallDynamicTool",
                {
                    "namespace": "cloud-computer",
                    "toolName": "CodingAgent",
                    "arguments": {**LAUNCH, "agent": "atlas"},
                },
                "toolu_launch",
            )
        ),
        Step(Use("mcp__atlas__SendToUser", {"content": "It needs a key.", "end_turn": True})),
    )
    with (
        rep_client(create_app()) as engine,
        mac_on_the_line(engine, "mac_commands") as mac,
        engine.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Build me a photo renamer on my Mac")

        assert mac.asks_nothing_for(0.3), mac.strays

    answered = fake_claude.sessions[-1].answers["toolu_launch"]
    assert CODING_NEEDS_A_KEY["claude"] in answered
    with closing(connect()) as database:
        assert database.execute("SELECT count(*) FROM coding_job_tokens").fetchone()[0] == 0
        assert database.execute("SELECT count(*) FROM approvals").fetchone()[0] == 0


CLAUDE_KEY = "sk-ant-api03-the-users-own-key"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


@pytest.fixture
def on_an_anthropic_key() -> Iterator[FakeProviders]:
    fake = FakeProviders(keys={CLAUDE_KEY}, fallback=("Started it on your Mac.",))
    own_model.use_http(fake)
    with closing(connect()) as database:
        model_keys.save(
            database, "anthropic", "claude-sonnet-5-5", SecretStr(CLAUDE_KEY), now=time.time()
        )
    yield fake
    own_model.use_http(None)


def test_on_the_users_anthropic_key_a_mac_job_speaks_the_messages_api_to_the_relay(
    client: TestClient, rpc: Rpc, on_an_anthropic_key: FakeProviders
) -> None:
    launch = {"namespace": "cloud-computer", "toolName": "CodingAgent", "arguments": LAUNCH}
    verdict = cast(dict[str, Any], allowed().arguments)
    on_an_anthropic_key.reply(ToolUse("CallDynamicTool", launch, "toolu_launch"))
    on_an_anthropic_key.reply(ToolUse(ANSWER_TOOL, verdict))
    with mac_on_the_line(client, "mac_commands") as mac:
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "Build me a photo renamer"})
        start = mac.next_ask()
        job_id = start["params"]["job_id"]
        folder = f"~/Atlas/coding-jobs/{job_id}"
        mac.answer(start, {"job_id": job_id, "state": "working", "folder": folder})
        rpc.events_until_complete(session_id=session)

    assert start["method"] == "coding.start"
    relay = start["params"]["relay"]
    assert relay["wire"] == "messages" and relay["token"]
    assert relay["base_url"] == f"/model-relay/{config.profile_name()}/v1"


def test_pi_launches_cleanly_without_relay_on_subscription_only_plan(
    on_the_claude_plan: None, fake_claude: FakeClaude
) -> None:
    from atlas.api.app import create_app

    fake_claude.fallback(json.dumps(allowed().arguments), when=reviewing)
    fake_claude.turn(
        Step(
            Use(
                "mcp__atlas__CallDynamicTool",
                {"namespace": "cloud-computer", "toolName": "CodingAgent", "arguments": LAUNCH},
                "toolu_launch_pi",
            )
        ),
        Step(Use("mcp__atlas__SendToUser", {"content": "Started Pi.", "end_turn": True})),
    )
    with (
        rep_client(create_app()) as engine,
        mac_on_the_line(engine, "mac_commands") as mac,
        engine.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("mac_execution.set", {"device_id": "mac-1", "mode": "always"})
        session = rpc.call("session.create")["session_id"]
        rpc.call("prompt.submit", {"session_id": session, "text": "Build me a photo renamer"})
        start = mac.next_ask()
        job_id = start["params"]["job_id"]
        mac.answer(
            start,
            {"job_id": job_id, "state": "working", "folder": f"~/Atlas/coding-jobs/{job_id}"},
        )
        rpc.events_until_complete(session_id=session)

    assert start["method"] == "coding.start"
    assert start["params"]["agent"] == "pi"
    assert start["params"]["relay"] is None
    with closing(connect()) as database:
        assert database.execute("SELECT count(*) FROM coding_job_tokens").fetchone()[0] == 0
