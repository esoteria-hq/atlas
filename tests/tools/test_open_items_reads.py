"""An Open items read (read, search_closed and the older get and search) changes nothing, so it is
answered under a task without the scope check a change goes through: a refused or changed scope
never blocks looking at the user's items."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import tasks
from atlas.store.db import connect
from atlas.tools.registry import JsonObject, ToolContext, dispatch
from tests.store.work_origins import NOW, asked

pytestmark = pytest.mark.anyio


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


async def _refused(name: str, args: JsonObject, context: ToolContext) -> str:
    return "The requested scope doesn't cover this."


async def _answered(name: str, args: JsonObject, context: ToolContext) -> str:
    return json.dumps({"answered": args["action"]})


@pytest.mark.parametrize("action", ["read", "search_closed", "get", "search"])
async def test_a_read_is_answered_whatever_the_scope_says(
    database: sqlite3.Connection, action: str
) -> None:
    later = NOW + 3600  # the asked task's own lease has run out: this run claims it
    task = tasks.claim(
        database, asked(database, "What did I close about Kush?").id, "run", now=later
    )
    assert task is not None
    context = ToolContext(
        task.session_id,
        MemoryStore(),
        database,
        task=task,
        clock=lambda: datetime.fromtimestamp(later + 1, UTC),
        authorize=_refused,
        routine_control=_answered,
    )

    outcome = await dispatch(
        "UpdateOpenItems",
        json.dumps({"action": action, "query": "kush"}),
        context,
        offered={"UpdateOpenItems"},
    )

    assert json.loads(outcome.output) == {"answered": action}
