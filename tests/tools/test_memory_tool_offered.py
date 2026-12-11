"""UpdateMemory offers forget only to work the user's own words started
(docs/adr/2026-10-30-who-may-change-memory.md)."""

import sqlite3
from contextlib import closing
from typing import Any

import pytest

from atlas.config import language_model
from atlas.harness.agent import Agent
from atlas.harness.prompt import Trigger
from atlas.store import tasks
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio


def _update_memory(database: sqlite3.Connection, session_id: str) -> dict[str, Any]:
    pinned = frozen_tools(database, session_id) + frozen_tool_catalog(database, session_id)
    return next(tool for tool in pinned if tool["name"] == "UpdateMemory")


async def _pinned(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str, *, subagent: bool
) -> dict[str, Any]:
    with closing(connect()) as database:
        agent = Agent(
            database, fake_openai.client(), language_model=language_model(), profile="dana"
        )
        fake_openai.reply("Looked.")
        root = agent.run(
            "root", "Priya wrote about Acme's renewal", trigger=trigger, toolset=toolset
        )
        async for _ in root.events:
            pass
        session_id = "root"
        if subagent:
            parent = tasks.current(database, "root")
            assert parent is not None
            fake_openai.reply("Found it.")
            child = agent.run(
                "child",
                "Find Acme's renewal date",
                trigger="job",
                toolset="child",
                parent_id=parent.id,
            )
            async for _ in child.events:
                pass
            session_id = "child"
        await agent.aclose()
        return _update_memory(database, session_id)


def _offers_forget(tool: dict[str, Any]) -> bool:
    actions = set(tool["parameters"]["properties"]["action"]["enum"])
    return {"forget", "replace"} <= actions


@pytest.mark.parametrize(
    "trigger,toolset",
    [
        ("chat", "chat"),
        ("compose", "compose"),
        ("job", "discussion"),
        ("job", "brief_discussion"),
    ],
)
async def test_the_users_own_work_may_forget(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str
) -> None:
    assert _offers_forget(await _pinned(fake_openai, trigger, toolset, subagent=False))


async def test_a_chats_subagent_may_forget(fake_openai: FakeOpenAI) -> None:
    assert _offers_forget(await _pinned(fake_openai, "chat", "chat", subagent=True))


@pytest.mark.parametrize(
    "trigger,toolset", [("event", "wake_up"), ("job", "routine"), ("job", "proactive")]
)
async def test_work_the_user_didnt_start_is_never_offered_forget(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str
) -> None:
    tool = await _pinned(fake_openai, trigger, toolset, subagent=False)

    assert tool["parameters"]["properties"]["action"]["enum"] == ["write"]
    assert "forget" not in tool["description"]
    assert "replace" not in tool["description"]
    assert "old_fact" not in tool["parameters"]["properties"]
    assert "forget" not in str(tool["parameters"]["properties"]["fact"])


@pytest.mark.parametrize("trigger,toolset", [("event", "wake_up"), ("job", "routine")])
async def test_a_subagent_of_work_the_user_didnt_start_is_never_offered_forget(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str
) -> None:
    tool = await _pinned(fake_openai, trigger, toolset, subagent=True)

    assert tool["parameters"]["properties"]["action"]["enum"] == ["write"]
    assert "forget" not in tool["description"]
    assert "replace" not in tool["description"]
