"""Waiting on the engine's background loops in a test for whole passes of a loop rather than real
time (`Passes`), and the count of a card's notifications. The waits themselves: `tests/waits.py`."""

from contextlib import closing
from typing import Any

import pytest

from atlas.api import brief_delivery, rolodex_envelopes
from atlas.store import db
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
