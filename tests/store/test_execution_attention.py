"""Not now's morning: the first 8am in the user's time zone after now."""

from datetime import datetime
from zoneinfo import ZoneInfo

from atlas.store.execution_attention import next_morning

_NEW_YORK = ZoneInfo("America/New_York")


def _at(*when: int) -> float:
    return datetime(*when, tzinfo=_NEW_YORK).timestamp()


def test_after_eight_it_is_tomorrows_eight() -> None:
    assert next_morning(_at(2026, 10, 9, 11, 0), _NEW_YORK) == _at(2026, 10, 10, 8, 0)
    assert next_morning(_at(2026, 10, 9, 8, 0), _NEW_YORK) == _at(2026, 10, 10, 8, 0)


def test_before_eight_it_is_this_mornings() -> None:
    assert next_morning(_at(2026, 10, 9, 1, 30), _NEW_YORK) == _at(2026, 10, 9, 8, 0)


def test_it_is_eight_on_the_clock_across_a_change_of_summer_time() -> None:
    # Summer time ends at 2am on 1 November 2026 in New York.
    assert next_morning(_at(2026, 10, 31, 22, 0), _NEW_YORK) == _at(2026, 11, 1, 8, 0)
    assert datetime.fromtimestamp(_at(2026, 11, 1, 8, 0), _NEW_YORK).hour == 8
