"""Forget everything over /ws and the changes that started a routine's runs: each run keeps a
preview of its change (the event's own data), and of each change that joined it before it began.
Afterwards no finished run's preview is left anywhere, while a run still waiting to begin keeps
its own and starts with them (.scratch/atlas-memory/issues/18-forget-everything-leaves-card-worth-
research.md)."""

import time
from contextlib import closing
from datetime import timedelta
from typing import Any

from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.table_scan import rows_holding
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

INSTRUCTION = "Look into the account each change names"
# What each change said, in the order they came.
SAID = (
    "Lena at Birch said the budget is 40k",
    "Omar at Fern wants the pilot moved to May",
    "Ines at Gorse is leaving the company",
    "Theo at Holly asked for the security review",
    "Mara at Ivy signed the order form",
)


def _a_runs_request(body: dict[str, Any]) -> bool:
    return INSTRUCTION in str(body)


def _ingest(rpc: Rpc, routine: str, number: int) -> str:
    """The change `number` reaches the routine; how it was admitted."""
    return str(
        rpc.call(
            "event.ingest",
            {
                "routine_id": routine,
                "event_id": f"change-{number}",
                "payload": {"note": SAID[number]},
            },
        )["status"]
    )


def _runs(rpc: Rpc, routine: str) -> list[str]:
    """Each of the routine's runs' status, newest first."""
    listed = rpc.call("routine.list")["routines"]
    return [run["status"] for run in next(r for r in listed if r["id"] == routine)["runs"]]


def _until(check: Any) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_forget_everything_leaves_no_finished_runs_change_and_a_waiting_run_starts_with_its_own(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Account changes",
            "instruction": INSTRUCTION,
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]["id"]
    fake_openai.reply("Nothing to do.", when=_a_runs_request)
    assert _ingest(rpc, routine, 0) == "started"
    _until(lambda: _runs(rpc, routine) == ["completed"])
    # Runs of a routine begin 5 minutes apart, so the next change waits and the one after joins it.
    assert _ingest(rpc, routine, 1) == "started"
    assert _ingest(rpc, routine, 2) == "attached"
    fake_openai.reply("Nothing to do.", when=_a_runs_request)
    clock.now += timedelta(minutes=5)
    _until(lambda: _runs(rpc, routine) == ["completed", "completed"])
    assert _ingest(rpc, routine, 3) == "started"
    assert _ingest(rpc, routine, 4) == "attached"

    rpc.call("rep.forget")

    with closing(connect()) as database:
        left = {words: rows_holding(database, words) for words in SAID}
    finished, waiting = SAID[:3], SAID[3:]
    assert {words: left[words] for words in finished} == {words: {} for words in finished}
    assert all(left[words] for words in waiting), left
    # The waiting run begins with the change that started it and the one that joined it.
    fake_openai.reply("Nothing to do.", when=_a_runs_request)
    clock.now += timedelta(minutes=5)
    _until(lambda: any(all(w in str(body) for w in waiting) for body in fake_openai.requests))
    _until(lambda: _runs(rpc, routine) == ["completed"] * 3)
