"""Saved sign-in tools refuse unattended runs before reading mail or using the cloud computer."""

import json
from collections.abc import Awaitable, Callable
from contextlib import closing

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import runs, sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message
from atlas.store.usage import Usage
from atlas.tools.password_manager import password_manager
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.sign_in_code import sign_in_code
from atlas.tools.tool_context import RunContext, ServiceContext
from tests.fakes.fake_cloud_computer import Unasked

NOW = 1_800_000_000.0


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        (sign_in_code, {"kind": "code", "ref": 4}),
        (sign_in_code, {"kind": "link"}),
        (password_manager, {"action": "fill", "manager": "bitwarden", "ref": 4}),
        (password_manager, {"action": "connect", "manager": "bitwarden"}),
    ],
)
# A run the chat's own helpers woke is still the user's turn
# (docs/adr/2026-11-18-the-chat-its-helpers-wake-is-still-the-users-turn.md).
@pytest.mark.parametrize("carried_on", ["background-command", "provider", "recovery"])
async def test_sign_ins_are_refused_after_the_users_turn_ended(
    tool: Callable[[JsonObject, ToolContext], Awaitable[str]],
    arguments: JsonObject,
    carried_on: str,
) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=NOW)
        message = sessions.add_message(database, "chat", Message("user", "Sign in"), now=NOW - 60)
        task = tasks.begin(
            database,
            session_id="chat",
            message_id=message,
            instruction="Sign in",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=NOW,
        )
        if carried_on == "recovery":
            database.execute(
                "INSERT INTO task_resumes(task_id,attempts,next_at) VALUES(?,1,?)", (task.id, NOW)
            )
        else:
            run = runs.begin(
                database,
                session_id="chat",
                task_id=task.id,
                trigger="chat",
                toolset="chat",
                surface=None,
                prompt_version=None,
                model="gpt-6-luna",
                now=NOW - 30,
            )
            runs.end(
                database, run.id, ending="waiting", detail=carried_on, usage=Usage(), now=NOW - 10
            )
        context = ToolContext(
            "chat",
            MemoryStore(),
            database,
            services=ServiceContext(cloud_computer=Unasked()),
            run_state=RunContext(trigger="chat", task=task),
        )

        refused = json.loads(await tool(arguments, context))

    assert "LeaveLoginCard" in refused["error"]


@pytest.mark.anyio
async def test_sign_in_code_returns_tool_error_when_cloud_computer_is_unavailable() -> None:
    from atlas.integrations import google
    from atlas.integrations.providers import Providers
    from atlas.store import connections
    from atlas.tools.no_cloud_computer import NO_CLOUD_COMPUTER
    from tests.fakes.fake_google import FakeGoogle

    with closing(connect()) as database:
        connections.save_connection(
            database,
            provider="google",
            address="dana@example.com",
            name="Dana",
            scopes=tuple(scope for _, scope in google.PRODUCTS),
            now=NOW,
        )
        sessions.create_session(database, "chat", source="chat", model="", now=NOW)
        message = sessions.add_message(database, "chat", Message("user", "Sign in"), now=NOW)
        task = tasks.begin(
            database,
            session_id="chat",
            message_id=message,
            instruction="Sign in",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=NOW,
        )
        context = ToolContext(
            "chat",
            MemoryStore(),
            database,
            services=ServiceContext(
                cloud_computer=None, providers=Providers(FakeGoogle().provider())
            ),
            run_state=RunContext(trigger="chat", task=task),
        )

        refused = json.loads(
            await sign_in_code({"kind": "code", "label": "Verification code"}, context)
        )

    assert refused == {"error": NO_CLOUD_COMPUTER}
