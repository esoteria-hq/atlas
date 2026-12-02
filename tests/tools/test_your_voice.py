"""The GetUserVoice tool, called as a run calls it: how the user writes, read fresh on every call,
and offered to every kind of run."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.memory import your_voice
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, dispatch
from atlas.tools.toolsets import tools_in

AT = datetime(2026, 10, 16, 15, 0, tzinfo=UTC)


def call(database: sqlite3.Connection) -> dict[str, Any]:
    context = ToolContext("session-1", MemoryStore(), database, clock=lambda: AT)
    outcome = asyncio.run(dispatch("GetUserVoice", "{}", context, offered={"GetUserVoice"}))
    return json.loads(outcome.output)


def test_before_a_voice_is_learned_it_says_so() -> None:
    with connect() as database:
        assert call(database) == {"message": "No writing style learned yet", "style": None}


def test_it_reads_the_style_as_it_is_now_so_a_correction_reaches_the_next_call() -> None:
    your_voice.save('Opens with "Hey".\nSigns off "— V".', at=AT.timestamp())
    with connect() as database:
        first = call(database)
        your_voice.take_off('Signs off "— V".')
        second = call(database)

    assert first == {"style": 'Opens with "Hey".\nSigns off "— V".', "learned_on": "2026-10-16"}
    assert second["style"] == 'Opens with "Hey".'


@pytest.mark.parametrize("toolset", ["chat", "compose", "proactive", "routine", "brief", "child"])
def test_every_kind_of_run_may_read_the_voice(toolset: str) -> None:
    assert "GetUserVoice" in tools_in(toolset)
