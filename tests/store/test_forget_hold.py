"""A live Forget everything holds every start of new work across processes and cuts off the memory
upkeep's run going; a crashed one never holds it."""

import sqlite3
import subprocess
import sys
import threading
from contextlib import closing

import pytest

from atlas.store import forget_hold, jobs, memory_upkeep
from atlas.store.db import connect
from tests.waits import HANG_GUARD, quiet_for, until


def _a_run_going(database: sqlite3.Connection) -> jobs.Claim:
    """The upkeep's run, claimed as its worker claims it."""
    claim = jobs.claim_due_job(database, now=1000, leases={memory_upkeep.JOB: 300})
    assert claim is not None
    return claim


def test_a_live_forget_holds_every_process_cuts_off_the_run_and_releases_on_error() -> None:
    with closing(connect()) as database, closing(connect()) as other:
        run = _a_run_going(other)
        with (
            pytest.raises(ValueError),
            forget_hold.holding(),
            memory_upkeep.cut_off(database, now=2000),
        ):
            assert not forget_hold.free()
            with pytest.raises(forget_hold.AlreadyHeld), forget_hold.holding():
                pass
            raise ValueError("interrupted")

        assert forget_hold.free()
        assert not jobs.still_running(other, run.run_id)
        assert jobs.find_job(other, memory_upkeep.JOB).next_run_at <= 2000


# Work asking whether it may start, as `free` asks (the lock file's lock, shared), held until it
# is told to go on.
_ASKING = (
    "import sys\n"
    "from atlas import paths\n"
    "from atlas.file_locks import LockFile\n"
    "paths.forget_everything_lock().parent.mkdir(parents=True, exist_ok=True)\n"
    "lock = LockFile(paths.forget_everything_lock())\n"
    "assert lock.take('shared', wait=False)\n"
    "print('asking', flush=True)\n"
    "sys.stdin.readline()\n"
)


def test_forget_everything_waits_out_work_asking_whether_it_may_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The engine and `atlas worker` each ask at every pass whether work may start, sharing the
    lock, so neither holds the other back, and Forget everything waits for an asker rather than
    refusing as if another Forget everything ran. Its patience is long here, so a loaded machine
    can't fail the test."""
    monkeypatch.setattr(forget_hold, "PATIENCE", HANG_GUARD)
    asker = subprocess.Popen(
        [sys.executable, "-c", _ASKING], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    took = threading.Event()

    def forget_everything() -> None:
        with forget_hold.holding():
            took.set()

    try:
        assert asker.stdin is not None and asker.stdout is not None
        assert asker.stdout.readline().strip() == "asking"
        assert forget_hold.free()
        forgetting = threading.Thread(target=forget_everything)
        forgetting.start()
        assert quiet_for(0.2, took.is_set)
        asker.stdin.write("go\n")
        asker.stdin.flush()
        forgetting.join(HANG_GUARD)
        assert took.is_set()
    finally:
        asker.kill()
        asker.communicate(timeout=HANG_GUARD)


def test_a_crashed_forget_releases_its_hold() -> None:
    with closing(connect()) as database:
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "from atlas.store import forget_hold\n"
                "import sys\n"
                "with forget_hold.holding():\n"
                " print('held', flush=True)\n"
                " sys.stdin.read()",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            assert child.stdout is not None
            assert child.stdout.readline().strip() == "held"
            assert not forget_hold.free()
            child.terminate()
            child.wait(timeout=HANG_GUARD)
            # Windows lets go of a dead process's lock a moment after the process ends.
            until(forget_hold.free)
            assert jobs.claim_due_job(database, now=5000, leases={memory_upkeep.JOB: 300})
        finally:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=HANG_GUARD)
