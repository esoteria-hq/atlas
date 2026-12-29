"""schedule_words falls back to quoting descending weekday ranges instead of crashing."""

import pytest

from atlas.proactive.routine_block import schedule_words


@pytest.mark.parametrize(
    "schedule",
    [
        "0 9 * * 5-1",
        "0 9 * * 6-0",
        "0 9 * * 1-3,5-1",
    ],
)
def test_schedule_words_falls_back_on_descending_weekday_ranges(schedule: str) -> None:
    assert schedule_words(schedule) == f'on the schedule "{schedule}"'


@pytest.mark.parametrize(
    ("schedule", "expected"),
    [
        ("0 8 * * 1-5", "every weekday at 8 am"),
        ("30 9 * * 1,3,5", "every Monday, Wednesday and Friday at 9:30 am"),
        ("0 9 * * 0", "every Sunday at 9 am"),
        ("0 9 * * 7", "every Sunday at 9 am"),
    ],
)
def test_schedule_words_formats_common_weekday_schedules(schedule: str, expected: str) -> None:
    assert schedule_words(schedule) == expected
