"""Checklist guidance and legacy capabilities at the public Agent boundary."""

import json
from contextlib import closing

import pytest

from atlas.config import language_model
from atlas.harness.agent import Agent
from atlas.harness.prompt import Trigger
from atlas.store import frozen_prompts, tasks
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent, task_note

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    "trigger,toolset",
    [
        ("chat", "chat"),
        ("compose", "compose"),
        ("job", "proactive"),
        ("event", "proactive"),
    ],
)
async def test_tool_using_surfaces_share_optional_checklist_context(
    fake_openai: FakeOpenAI, trigger: Trigger, toolset: str
) -> None:
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    {
                        "id": "work",
                        "text": "Review source",
                        "status": "blocked",
                        "note": "Need input",
                    }
                ],
            },
        )
    )
    fake_openai.reply("Need input.")
    with closing(connect()) as database:
        agent = Agent(
            database, fake_openai.client(), language_model=language_model(), profile="dana"
        )
        run = agent.run("surface", "Review the source", trigger=trigger, toolset=toolset)
        async for _ in run.events:
            pass
        await agent.aclose()
    # The next call reads the list in the todo_list step's own result: no note is rebuilt for it.
    [result] = [
        i for i in conversation(fake_openai.requests[-1]) if i["type"] == "function_call_output"
    ]
    assert "Review source" in json.dumps(result["output"])
    # A background run that delegates keeps its to-do list as its queue, as Grok Bot's TodoWrite
    # is; the user's chat keeps what they have going on in Open items, so it is told of no second
    # list, and a Compose press, one request with one result, of no list at all.
    told = prompt_sent(fake_openai.requests[0])
    if trigger == "compose":
        assert "TodoWrite" not in told
    elif trigger == "chat":
        assert "TodoWrite is your queue" not in told
    else:
        assert "TodoWrite is your queue" in told


async def test_legacy_refresh_keeps_tool_free_children_empty_and_preserves_trigger_instructions(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Parent prepared.")
    fake_openai.reply("Child answered.")
    fake_openai.reply("Child answered again.")
    with closing(connect()) as database:
        agent = Agent(
            database, fake_openai.client(), language_model=language_model(), profile="dana"
        )
        root = agent.run("root", "Explain the renewal", trigger="chat", toolset="chat")
        async for _ in root.events:
            pass
        parent = tasks.current(database, "root")
        assert parent is not None
        run = agent.run(
            "child",
            "Read terms",
            trigger="job",
            toolset="child",
            instructions="Only read terms.",
            parent_id=parent.id,
            allowed_tools=frozenset(),
        )
        async for _ in run.events:
            pass
        frozen_prompts.freeze_system_prompt(database, "child", "An older prompt.")
        frozen_prompts.set_prompt_version(database, "child", "an-older-version")
        run = agent.run(
            "child", "Read terms again", trigger="job", toolset="child", parent_id=parent.id
        )
        async for _ in run.events:
            pass
        await agent.aclose()
    assert all(not request.get("tools") for request in fake_openai.requests[1:])
    assert "Only read terms." in prompt_sent(fake_openai.requests[-1])


async def test_existing_root_sessions_receive_the_internal_tool_without_losing_their_instructions(
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Earlier answer.")
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [{"id": "review", "text": "Review current sources", "status": "pending"}],
            },
        )
    )
    fake_openai.reply("Progress retained.")
    with closing(connect()) as database:
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=language_model(),
            profile="dana",
        )
        run = agent.run(
            "legacy",
            "Review sources",
            trigger="job",
            toolset="proactive",
            instructions="Use fresh funding sources.",
        )
        async for _ in run.events:
            pass
        frozen_prompts.freeze_tool_catalog(database, "legacy", [])
        frozen_prompts.set_prompt_version(database, "legacy", "an-older-version")
        frozen_prompts.freeze_tools(
            database,
            "legacy",
            [
                tool
                for tool in frozen_prompts.frozen_tools(database, "legacy")
                if tool["name"] != "TodoWrite"
            ],
        )
        run = agent.run("legacy", "Review again", trigger="job", toolset="proactive")
        async for _ in run.events:
            pass
        await agent.aclose()
    assert "TodoWrite" in {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
    assert "Use fresh funding sources." in prompt_sent(fake_openai.requests[-1])
    assert '"text": "Review current sources"' in task_note(fake_openai.requests[-1])
