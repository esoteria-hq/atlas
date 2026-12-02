"""Dispatch applies the user's permission levels to every call; with no level check installed it
refuses the call rather than running it as though the user had set no levels."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.action_decision import levels
from atlas.tools.registry import ToolContext, dispatch

pytestmark = pytest.mark.anyio


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


async def test_a_call_with_no_level_check_installed_is_refused(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(levels, "_gate", None)  # as if permission_gate never loaded
    context = ToolContext(
        "chat", MemoryStore(), database, clock=lambda: datetime(2026, 11, 5, tzinfo=UTC)
    )

    outcome = await dispatch("TodoWrite", json.dumps({"todos": []}), context, offered={"TodoWrite"})

    assert not outcome.ok
    assert "permission" in json.loads(outcome.output)["error"].lower()
