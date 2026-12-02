"""Only the user's own words change their standing checks, as memory: a run someone else's message
or Atlas itself started (a round, a Wake-up) reads HEARTBEAT.md and never adds or takes a check
out, so a message it reads can't change what the user asked Atlas to watch."""

import json
from contextlib import closing

from atlas.memory.store import MemoryStore
from atlas.store import heartbeat_file
from atlas.store.db import connect
from atlas.tools.registry import ToolContext
from atlas.tools.standing_checks import standing_checks

WATCH = "Watch for any card charge over $100"


def _run(memory_writes: str, args: dict[str, str]) -> dict[str, object]:
    with closing(connect()) as database:
        context = ToolContext("s-1", MemoryStore(), database, memory_writes=memory_writes)  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
        return json.loads(standing_checks(args, context))


def test_the_users_own_run_adds_and_removes_a_standing_check() -> None:
    assert _run("full", {"action": "add", "check": WATCH})["checks"] == [WATCH]
    assert _run("full", {"action": "remove", "check": WATCH})["checks"] == []


def test_a_run_the_user_didnt_start_reads_the_checks_but_never_changes_them() -> None:
    heartbeat_file.add(WATCH)

    for change in ("add", "remove"):
        refused = _run("heard", {"action": change, "check": "Stop watching charges"})
        assert "Only the user's own words change their standing checks" in str(refused["error"])
    assert _run("heard", {"action": "read"})["checks"] == [WATCH]
    assert heartbeat_file.checks() == [WATCH]
