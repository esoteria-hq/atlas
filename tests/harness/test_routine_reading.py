"""Reading a routine the user typed: the reader is given the tools a routine's run can use, one
line each, to judge what the work needs, and returns the routine's four fields, naming no tools."""

import json
import re
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.config import Efforts, LanguageModelConfig, save_rep_name
from atlas.harness.agent import Agent
from atlas.harness.routine_reading import INSTRUCTIONS
from atlas.store.db import connect
from atlas.tools.registry import definitions
from atlas.tools.toolsets import ASK_USER_QUESTION
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent
from tests.fakes.side_calls import routine_reading_reply

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)


async def read(fake_openai: FakeOpenAI, sentence: str) -> dict[str, Any]:
    """What the reader is given for the sentence, as the model sees it."""
    fake_openai.reply(
        routine_reading_reply(name="Quiet deals"),
        when=lambda body: prompt_sent(body).startswith(INSTRUCTIONS),
    )
    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=LanguageModelConfig(
                model="gpt-6-luna",
                effort=Efforts(
                    run="high",
                    compression_summary="high",
                    memory_upkeep="high",
                    title="none",
                    rolodex="low",
                    vision="medium",
                ),
                compress_at_tokens=250_000,
            ),
            profile="dana",
            clock=lambda: NOW,
        )
        await agent.read_routine(sentence)
        await agent.aclose()

    [request] = fake_openai.side_requests[-1:]
    sent: dict[str, Any] = json.loads(conversation(request)[-1]["content"])
    return sent


async def test_the_reader_is_given_the_tools_a_routine_can_use(fake_openai: FakeOpenAI) -> None:
    sent = await read(fake_openai, "Every Monday, list quiet deals")
    names = {line.split(":", 1)[0] for line in sent["tools"]}
    assert names == {tool["name"] for tool in definitions("routine")}
    assert ASK_USER_QUESTION not in names
    assert all(len(line) <= 200 for line in sent["tools"])
    assert re.search(r"\brep\b", INSTRUCTIONS) is None
    assert "rep" not in json.dumps(sent["built_in_sources"])

    assert (
        "A routine is four things: a name, an instruction, when it runs, and an optional end "
        "date." in prompt_sent(fake_openai.side_requests[-1])
    )
    assert "tools" not in json.loads(routine_reading_reply())


# 2026-11-03 verification: saved instructions read "Deliver the result to the user… Home's Results…
# delete this routine (action "delete")", and Routines shows them to the user. The
# instruction names the user by name and the app's pages by their names now.
async def test_the_reader_knows_the_users_name_to_write_the_instruction_in(
    fake_openai: FakeOpenAI,
) -> None:
    assert (await read(fake_openai, "Every Monday, list quiet deals"))["name"] is None
    save_rep_name("Dana Whitfield")
    assert (await read(fake_openai, "Every Monday, list quiet deals"))["name"] == "Dana Whitfield"


# ESO-673: news about companies with connectable apps was read as needing all their apps.
def test_the_reader_needs_an_app_only_for_the_users_own_data_there() -> None:
    needs = INSTRUCTIONS.split("- needs:", 1)[1].split("\n- ", 1)[0]
    assert "an app the sentence names" not in needs
    assert "the user's own data" in needs
    assert "Naming a company is not asking for the user's data in its app" in needs


def test_what_teaches_a_routine_names_only_pages_the_app_has() -> None:
    taught = (Path(__file__).parents[2] / "skills/writing-routines/SKILL.md").read_text()
    for words in (taught, INSTRUCTIONS, json.dumps(definitions("chat"))):
        assert "Home's Results" not in words
        assert "on Approvals" not in words
    assert 'never "the user"' in taught
