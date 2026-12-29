"""Asking about a routine's run is the user's own conversation."""

import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.store import frozen_prompts
from atlas.store.db import open_database
from atlas.tools.registry import capability_names
from tests.api.atlas_card_results import RESULT, settled
from tests.api.memory_calls import entries_on_disk, write_entries
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import routine_run
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_asking_about_a_run_is_a_chat_with_the_run_attached_and_the_routine_tools(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    fake_openai.reply("Found three prospects.")
    task_id = routine_run(rpc)
    assert settled(rpc, task_id)["task"]["status"] == "completed"
    before = len(fake_openai.requests)

    fake_openai.reply("They each hired a sales lead this month.")
    asked = rpc.call("execution.ask", {"task_id": task_id, "text": "Why these three?"})
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) <= before:
        assert time.monotonic() < deadline
        time.sleep(0.02)

    request = fake_openai.requests[before]
    assert "# Chat" in prompt_sent(request)
    assert "# Running a routine" not in prompt_sent(request)
    assert "Weekly prospects" in prompt_sent(request)
    question = str(conversation(request)[-1]["content"])
    assert question.startswith("Why these three?")
    assert "Attached by Atlas, the run they're asking about: Weekly prospects, run at" in question
    with closing(open_database()) as database:
        names = capability_names(
            frozen_prompts.frozen_tools(database, asked["session_id"]),
            frozen_prompts.frozen_tool_catalog(database, asked["session_id"]),
        )
    assert "UpdateRoutine" in names


def test_a_run_only_adds_to_memory_and_the_users_question_about_it_may_change_it(
    rpc: Rpc, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", "Acme renews in March")
    take_off = ToolCall("UpdateMemory", {"action": "forget", "section": "Facts", "fact": "Acme"})
    fake_openai.reply(take_off)
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    task_id = routine_run(rpc)
    assert settled(rpc, task_id)["task"]["status"] == "completed"
    assert entries_on_disk(isolated_home, "MEMORY.md") == ["Acme renews in March"]

    fake_openai.reply(take_off)
    fake_openai.reply("Taken off.")
    rpc.call("execution.ask", {"task_id": task_id, "text": "Acme doesn't renew; forget that."})

    deadline = time.monotonic() + HANG_GUARD
    while "Acme renews in March" in entries_on_disk(isolated_home, "MEMORY.md"):
        assert time.monotonic() < deadline
        time.sleep(0.02)
