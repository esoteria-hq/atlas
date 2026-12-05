"""Waiting on the engine's background loops in a test for whole passes of a loop rather than real
time (`Passes`, `engine_passes`, `engine_acted`), and the count of a card's notifications."""

from contextlib import closing
from typing import Any

import pytest

from atlas.api import brief_delivery, rolodex_envelopes, task_recovery
from atlas.store import db
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.runs_due import Settle
from tests.waits import until


def notifications_of(task_id: str) -> int:
    """How many notifications were recorded for the card `task_id`, claimed or not."""
    with closing(db.connect()) as database:
        return database.execute(
            "SELECT count(*) FROM task_notifications WHERE task_id=?", (task_id,)
        ).fetchone()[0]


def brief_passes(monkeypatch: pytest.MonkeyPatch, part: str) -> "Passes":
    """The brief delivery loop's passes, counted by `part` (the function each pass calls for it:
    `morning`, `premeetings`, `postmeetings`), each 50 ms from the last rather than half a second,
    so a test that waits whole passes for each clock move waits a tenth as long."""
    monkeypatch.setattr(brief_delivery, "PASS_EVERY", 0.05)
    return Passes(monkeypatch, f"atlas.api.brief_delivery.{part}")


def engine_passes(fake: FakeOpenAI, more: int = 2) -> None:
    """Until the engine's pass loop has ended `more` passes from now, the first of which may have
    begun before now, so every step of a whole pass (due work taken up, waiting cards and runs
    woken) has seen what the test just did."""
    settle = fake.settle
    assert isinstance(settle, Settle)
    assert settle.engine.passes(more), "no engine is making passes"


def engine_acted(fake: FakeOpenAI) -> None:
    """Until the engine's pass loop has seen what the test just did and each run it started then
    has called the model and ended (`FakeOpenAI.settle`), so the test can assert what didn't
    happen: a run nothing scripted a reply for still calls the model, failing."""
    engine_passes(fake)
    settle = fake.settle
    assert settle is not None
    settle()


def cloud_upkeep_passes(monkeypatch: pytest.MonkeyPatch) -> "Passes":
    """The cloud computer's upkeep passes (Stops owed, coding jobs and commands followed, tokens
    renewed), each a tenth of a second from the last rather than half a second."""
    monkeypatch.setattr(task_recovery, "UPKEEP_EVERY", 0.1)
    return Passes(monkeypatch, "atlas.api.task_recovery._upkeep")


def envelope_passes(monkeypatch: pytest.MonkeyPatch) -> "Passes":
    """The envelope reader's passes, each 50 ms from the last rather than a second."""
    monkeypatch.setattr(rolodex_envelopes, "_IDLE", 0.05)
    return Passes(monkeypatch, "atlas.api.rolodex_envelopes.passed")


class Passes:
    """Counts a loop's passes by the function it calls once a pass (`target`, as a dotted path),
    so a test can let the loop see the clock where it is before asserting nothing more happened."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, target: str) -> None:
        module, _, name = target.rpartition(".")
        called = getattr(__import__(module, fromlist=[name]), name)
        self.count = 0

        def counted(*args: Any, **kwargs: Any) -> Any:
            try:
                return called(*args, **kwargs)
            finally:
                self.count += 1

        monkeypatch.setattr(target, counted)

    def wait(self, more: int = 2) -> None:
        """Until the loop has made `more` whole passes from now."""
        start = self.count
        until(lambda: self.count >= start + more)
