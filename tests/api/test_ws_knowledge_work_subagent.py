"""A knowledgeWork Subagent builds decks, sheets and documents: it alone of the Subagent types
loads skills of its own, on Grok Bot's shared helper prompt."""

import time
from contextlib import closing

from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from tests.api.grok_words import grok_words
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def test_knowledgework_loads_skills_and_builds_documents_as_an_executor_does_not(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    for subagent_type in ("knowledgeWork", "executor"):
        fake_openai.reply(
            ToolCall(
                "Task",
                {
                    "subagent_type": subagent_type,
                    "description": "Acme's deck",
                    "prompt": "Build a five-slide deck on Acme's renewal.",
                },
            ),
            when=_parent,
        )
    fake_openai.fallback_reply("Status: done", when=_child)
    fake_openai.fallback_reply("On it.", when=_parent)
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Build a deck on Acme's renewal, and have a general worker try too")
    deadline = time.monotonic() + HANG_GUARD
    while not all(t["status"] == "completed" for t in rpc.call("task.list")["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)

    offered: dict[str, set[str]] = {}
    with closing(connect()) as database:
        for task in rpc.call("task.list")["tasks"]:
            if task["parent_id"]:
                catalog = frozen_tool_catalog(database, task["session_id"])
                offered[task["subagent_type"]] = {tool["name"] for tool in catalog}
    assert {"Skill", "WriteDocument"} <= offered["knowledgeWork"]
    assert not {"Skill", "WriteDocument"} & offered["executor"]
    openings = {
        prompt_sent(body).split("\n", 1)[0] for body in fake_openai.requests if _child(body)
    }
    assert "You are Atlas running as the knowledgeWork Subagent." in openings
    knowledge = next(
        prompt_sent(body)
        for body in fake_openai.requests
        if prompt_sent(body).startswith("You are Atlas running as the knowledgeWork Subagent.")
    )
    # Grok Bot's knowledgeWork base: no irreversible-actions section, its own no-user line.
    assert "just do the work and report what you found or did" in knowledge
    assert "## Irreversible and externally visible actions" not in knowledge
    assert "## Your report" in knowledge and grok_words(knowledge) == []
