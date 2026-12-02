"""Waiting in a test for the engine's model calls to arrive and its tasks to settle."""

import time
from contextlib import closing

from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

_ENDED = {"completed", "failed", "stopped"}


def at_rest(listed: list[Json]) -> bool:
    """Whether no task task.list gave has a run going or still to come. One waiting on its
    Subagents is woken on the engine's next pass once their work has ended, to give their reports,
    so it is at rest only while one of them still works or waits: a reply scripted meanwhile for
    other work would go to it."""
    for task in listed:
        if task["status"] in _ENDED:
            continue
        if task["status"] != "waiting":
            return False
        children = [child for child in listed if child["parent_id"] == task["id"]]
        if task["wait_reason"] == "children" and all(c["status"] in _ENDED for c in children):
            return False
    return True


def wait_calls(rpc: Rpc, fake: FakeOpenAI, count: int) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while (
        len(fake.requests) < count
        or any(task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"])
        or deciding()
    ):
        assert time.monotonic() < deadline, (len(fake.requests), count, rpc.call("task.list"))
        time.sleep(0.02)


def wait_progressing(rpc: Rpc, fake: FakeOpenAI, count: int) -> None:
    """Wait for `count` model calls for as long as they keep arriving: load slows each page, so
    only a stall (no new call for `HANG_GUARD`) fails, never the total time a long run takes."""
    seen, deadline = len(fake.requests), time.monotonic() + HANG_GUARD
    while len(fake.requests) < count or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        if len(fake.requests) != seen:
            seen, deadline = len(fake.requests), time.monotonic() + HANG_GUARD
        assert time.monotonic() < deadline, (len(fake.requests), count, rpc.call("task.list"))
        time.sleep(0.02)


def deciding() -> bool:
    """Whether background work's reports still wait for the Coordinator's decision, or a shown
    report still awaits its first valuation."""
    with closing(connect()) as database:
        return (
            database.execute(
                "SELECT 1 FROM coordinator_reports WHERE decision IS NULL UNION ALL "
                "SELECT 1 FROM financial_cards f JOIN coordinator_reports r ON "
                "f.kind='execution' AND f.card_id=r.task_id WHERE r.decision='show' "
                "AND f.eligible=1 AND (f.state='pending' OR "
                "(f.state='researching' AND f.attempts<=1))"
            ).fetchone()
            is not None
        )


def received(source: str, count: int = 1) -> bool:
    """Whether Atlas holds `count` changes from `source`, run or not: the moment a test changes
    what a queued change's Wake-up will find."""
    with closing(connect()) as database:
        [held] = database.execute(
            "SELECT COUNT(*) FROM proactive_observations WHERE source=?", (source,)
        ).fetchone()
        return held >= count
