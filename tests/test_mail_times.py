"""An invitation's times as calendars really write them: a floating time is on the reader's clock,
a zone Atlas can't read keeps its times as written, never as UTC, and a repeat whose UNTIL is a day
still says when it next takes place."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas import mail_times

KOLKATA = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)


def calendar(*lines: str) -> str:
    return "\r\n".join(["BEGIN:VCALENDAR", "BEGIN:VEVENT", *lines, "END:VEVENT", "END:VCALENDAR"])


def test_a_floating_time_is_on_the_readers_clock() -> None:
    shown = mail_times.invitation_shown(calendar("DTSTART:20261105T120000"), KOLKATA, NOW)

    assert shown is not None and shown["start"] == "2026-11-05T12:00:00+05:30"


def test_a_zone_atlas_cant_read_keeps_its_times_as_written() -> None:
    shown = mail_times.invitation_shown(
        calendar("DTSTART;TZID=Custom Zone 1:20261105T120000"), KOLKATA, NOW
    )

    assert shown is not None and "start" not in shown
    assert shown["start_as_written"] == "2026-11-05T12:00:00"
    assert shown["in_a_zone_atlas_cannot_read"] == "Custom Zone 1"


def test_a_repeat_ending_on_a_day_still_says_when_it_next_takes_place() -> None:
    shown = mail_times.invitation_shown(
        calendar(
            "DTSTART;TZID=America/New_York:20261020T120000", "RRULE:FREQ=DAILY;UNTIL=20261130"
        ),
        KOLKATA,
        NOW,
    )

    assert shown is not None and shown["next"] == {
        "start": "2026-11-03T22:30:00+05:30",
        "in_its_zone": {"zone": "America/New_York", "start": "2026-11-03T12:00:00-05:00"},
    }
