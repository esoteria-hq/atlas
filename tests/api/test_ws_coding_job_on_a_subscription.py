"""A coding job asked for while a Self-hosted Atlas runs on the user's Claude subscription with no
AI key: Atlas's coding agent calls the model itself, which the subscription can't serve, so the
launch is refused before anything starts, in plain words saying a coding job still needs a key.
No card is shown, no relay token is made and the Mac is asked nothing."""

import json
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas import config
from atlas.harness.subscription_choice import CODING_NEEDS_A_KEY
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_ws_claude_subscription import fake_claude as fake_claude
from tests.fakes.fake_claude import FakeClaude, Step, Use, reviewing
from tests.fakes.reviewer import allowed

LAUNCH = {
    "action": "launch",
    "prompt": "Build a small tool that renames my photos by date.",
    "new_repo": True,
    "where": "mac",
}


@pytest.fixture
def on_the_claude_plan(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The key file holds no model key and config.yaml runs the chats on the Claude plan."""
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
                {"namespace": "cloud-computer", "toolName": "CodingAgent", "arguments": LAUNCH},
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
