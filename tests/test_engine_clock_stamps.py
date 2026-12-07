"""Outside tests the engine's clock is the real one, and a stamp taken from it is stored as the
wall-clock read it replaced stored it: seconds since the epoch as a float, and a Rolodex page dated
by this computer's day."""

import time
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime

import pytest

from atlas.memory import log
from atlas.memory.store import MemoryStore
from atlas.proactive.worker import SystemClock
from atlas.store import allowances
from atlas.store.db import connect
from atlas.store.rolodex_forgotten import left_out_record
from atlas.store.rolodex_pages import edit_day

# The engine clock's readings are whole microseconds; time.time() keeps a little more.
MICROSECOND = 1e-6


@pytest.fixture
def far_east(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """This computer on UTC+14, where the day turns half a day before UTC's."""
    monkeypatch.setenv("TZ", "Pacific/Kiritimati")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_a_paid_calls_reservation_is_stamped_in_epoch_seconds() -> None:
    with closing(connect()) as database:
        before = time.time()
        held = allowances.reserve(0.5, profile=allowances.of_profile(database, SystemClock()))
        allowances.settle(held, 0.25)
        after = time.time()
        created, settled = database.execute(
            "SELECT created_at, settled_at FROM call_allowances"
        ).fetchone()

    assert isinstance(created, float)
    assert isinstance(settled, float)
    assert before - MICROSECOND <= created <= settled <= after + MICROSECOND


def test_a_memory_change_is_logged_in_epoch_seconds_and_reads_back_the_same() -> None:
    before = time.time()
    MemoryStore().add("memory", "Drafts under 120 words.", "Preferences")
    after = time.time()

    changes = log.read()

    assert changes is not None
    [added] = [change for change in changes if change.op == "add"]
    assert isinstance(added.at, float)
    assert before - MICROSECOND <= added.at <= after + MICROSECOND


@pytest.mark.usefixtures("far_east")
def test_a_rolodex_page_is_dated_by_this_computers_day_not_utcs() -> None:
    late_in_utcs_day = datetime(2026, 10, 23, 12, tzinfo=UTC).timestamp()

    page = left_out_record(
        ["tom@fabrikam.com"],
        {"by": "them", "source": "provider", "why": "STOP"},
        edit_day(late_in_utcs_day),
    )

    assert "updated: 2026-10-24\n" in page


@pytest.mark.usefixtures("far_east")
def test_a_rolodex_pages_day_is_the_day_date_today_read() -> None:
    before = date.today()
    day = edit_day(time.time())
    after = date.today()

    assert day in {before, after}
