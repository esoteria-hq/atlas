"""The recovery loop survives one bad item: a step of its upkeep that breaks never stops work
starting, and work whose preparation breaks ends with its card stuck rather than left running
(`.scratch/card-system/spec.md` decision 1). A database held past its wait while the loop reads
the ready work or fails one task is waited out at the next pass, and a cloud upkeep pass that
breaks is followed by the next; none of them ends its loop, which health shows never restarted."""

import sqlite3
import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import briefs, tasks
from tests.api.atlas_card_results import settled
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import routine_run
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD, until


def _breaks(*_args: object, **_kwargs: object) -> None:
    raise RuntimeError("a bug in Atlas")


def test_work_still_starts_while_a_step_of_the_loops_upkeep_breaks(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atlas.store.stuck_fixes.connected", _breaks)
    fake_openai.reply("Nothing new this week.")
    assert settled(rpc, routine_run(rpc))["task"]["status"] == "completed"


def test_work_whose_preparation_breaks_ends_stuck_not_running(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reads_a_source(_database: sqlite3.Connection, task: tasks.Task) -> bool:
        return task.subagent_type == "routineRun"

    monkeypatch.setattr("atlas.api.task_recovery.routine_monitoring.has_source", reads_a_source)

    async def breaks(*_args: object) -> bool:
        raise RuntimeError("a bug in Atlas")

    monkeypatch.setattr("atlas.api.task_recovery.routine_monitoring.prepare", breaks)
    first = settled(rpc, routine_run(rpc))
    assert first["task"]["status"] == "failed"
    assert rpc.call("execution.list")["cards"] == []
    routine_id = first["routine_id"]
    repeated = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    assert settled(rpc, repeated)["task"]["status"] == "failed"
    [routine] = until(
        lambda: [
            r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id and r["stuck"]
        ],
    )
    assert routine["stuck"]["fix"] == "try_again"
    assert "problem starting" in routine["stuck"]["reason"]
    assert rpc.call("execution.list")["cards"] == []
    assert fake_openai.requests == []


def _locked_for(times: int, real: Callable[..., Any]) -> Callable[..., Any]:
    """`real`, but the first `times` calls find the database held past the wait."""
    left = [times]

    def call(*args: Any, **kwargs: Any) -> Any:
        if left[0] > 0:
            left[0] -= 1
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **kwargs)

    return call


def _restarts(client: TestClient, name: str) -> int:
    loops = {loop["name"]: loop for loop in client.get("/health").json()["loops"]}
    return int(loops[name]["restarts"])


def test_work_starts_after_the_database_was_locked_while_reading_the_ready_work(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atlas.api.task_recovery.tasks.ready", _locked_for(3, tasks.ready))
    fake_openai.reply("Nothing new this week.")

    assert settled(rpc, routine_run(rpc))["task"]["status"] == "completed"
    assert _restarts(client, "task_recovery") == 0


def test_work_starts_after_the_database_was_locked_while_failing_work_that_couldnt_start(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atlas.api.task_recovery.briefs.expired", _locked_for(1, briefs.expired))
    monkeypatch.setattr("atlas.api.task_recovery.tasks.fail", _locked_for(1, tasks.fail))
    fake_openai.reply("Nothing new this week.")

    # The first try fails and so does recording it; the task is still ready, so the next pass
    # tries it again.
    assert settled(rpc, routine_run(rpc))["task"]["status"] == "completed"
    assert _restarts(client, "task_recovery") == 0


def test_a_cloud_upkeep_pass_that_breaks_is_followed_by_the_next(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    cleanups: list[float] = []

    async def cleanup(*_args: object, **_given: object) -> None:
        cleanups.append(time.monotonic())
        if len(cleanups) == 1:
            raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr("atlas.api.task_recovery.retry_cleanup", cleanup)
    deadline = time.monotonic() + HANG_GUARD
    while len(cleanups) < 2:
        assert time.monotonic() < deadline, "the cloud upkeep stopped after its failing pass"
        time.sleep(0.05)

    assert _restarts(client, "cloud_upkeep") == 0
