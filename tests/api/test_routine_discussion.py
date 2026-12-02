"""Asking about a routine's run is the user's own conversation: it reads Atlas's Chat instructions,
the run it is about comes attached and labelled as Atlas's, and the routine tools are there for an
explicit request to run it again or change it. An answer to a run's question names the question
it settles."""

import json
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas.store import frozen_prompts
from atlas.store.db import open_database
from atlas.tools.registry import capability_names
from tests.api.atlas_card_results import RESULT, settled
from tests.api.atlas_goals import make_open_item_check
from tests.api.memory_calls import entries_on_disk, write_entries
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import routine_run
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent, task_note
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


def test_an_answer_to_a_checks_question_names_the_question_it_settles(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Compare delivered prices",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {"questions": [{"question": "Delivery country?", "options": ["India", "Europe"]}]},
        )
    )
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert settled(rpc, task_id)["task"]["status"] == "waiting"
    asked = rpc.call("task.questions", {"task_id": task_id})
    fake_openai.reply("Delivery to India is available.")

    rpc.call(
        "task.answer", {"task_id": task_id, "question_id": asked["question_id"], "text": "India"}
    )

    deadline = time.monotonic() + HANG_GUARD
    while settled(rpc, task_id)["task"]["status"] != "completed":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    said = 'The user\'s answer to "Delivery country?" (task ' + task_id + "): India"
    assert json.dumps(said)[1:-1] in task_note(fake_openai.requests[-1])


def test_a_run_only_adds_to_memory_and_the_users_question_about_it_may_change_it(
    rpc: Rpc, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    """A routine's run reads other people's text, so it can't take a memory line off; the user's
    own discussion of the run can."""
    write_entries(isolated_home, "MEMORY.md", "Acme renews in March")
    take_off = ToolCall("UpdateMemory", {"action": "forget", "section": "Facts", "fact": "Acme"})
    fake_openai.reply(take_off)
    # The run ends with its result.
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
