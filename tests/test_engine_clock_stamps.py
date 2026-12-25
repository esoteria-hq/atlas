"""Outside tests the engine's clock is the real one, and a stamp taken from it is stored as the
wall-clock read it replaced stored it: seconds since the epoch as a float, and a Rolodex page dated
by this computer's day."""

import time
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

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


@pytest.mark.usefixtures("far_east")
def test_a_rolodex_page_is_dated_by_this_computers_day_not_utcs() -> None:
    late_in_utcs_day = datetime(2026, 10, 23, 12, tzinfo=UTC).timestamp()

    page = left_out_record(
        ["tom@fabrikam.com"],
        {"by": "them", "source": "provider", "why": "STOP"},
        edit_day(late_in_utcs_day),
    )

    assert "updated: 2026-10-24\n" in page
