"""Which meeting a Meeting-notes app's answer has notes of."""

from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from atlas.api.contracts.meetings import Meeting
from atlas.api.meeting_notes import entries, find, moment
from tests.fakes.fake_granola import GranolaMeeting, meetings_data

USER = "user@example.com"
OWN = frozenset({USER})
START = datetime(2026, 10, 9, 13, tzinfo=UTC)


def meeting(
    title: str = "Acme pilot review",
    start: datetime = START,
    guests: tuple[str, ...] = ("buyer@acme.com",),
    identity: str = "acme",
) -> Meeting:
    return Meeting(
        id=identity,
        title=title,
        start=start,
        end=start + timedelta(hours=1),
        attendees=[USER, *guests],
    )


def held(
    title: str = "Acme pilot review",
    start: datetime = START,
    guests: tuple[str, ...] = ("buyer@acme.com",),
) -> GranolaMeeting:
    return GranolaMeeting("granola-" + title, title, start, (USER, *guests), "Notes.", "")


def answer(*meetings: GranolaMeeting) -> dict[str, str]:
    return {"text": meetings_data(list(meetings))}


def test_granolas_own_answer_is_one_entry_per_meeting_with_its_time_and_guests() -> None:
    text = (
        '<meetings_data from="Oct 2, 2026" to="Oct 9, 2026" count="2">\n'
        '<meeting id="0dba4400" title="Acme pilot review" date="Oct 9, 2026 3:00 PM GMT+2">\n'
        "  <known_participants>Sam (note creator) from Example &lt;user@example.com&gt;,"
        " Priya from Acme &lt;Buyer@Acme.com&gt;</known_participants>\n"
        "</meeting>\n"
        '<meeting id="1f2e" title="Weekly sync &amp; plan" date="Oct 2, 2026 9:30 AM">\n'
        "  <known_participants>Sam (note creator) <user@example.com></known_participants>\n"
        "</meeting>\n"
        "</meetings_data>"
    )

    acme, weekly = entries({"text": text})

    assert acme.title == "Acme pilot review"
    assert acme.when == START
    assert acme.people == {USER, "buyer@acme.com"}
    assert (weekly.title, weekly.when) == ("Weekly sync & plan", datetime(2026, 10, 2, 9, 30))
    assert weekly.people == {USER}


@pytest.mark.parametrize(
    ("written", "read"),
    [
        ("Oct 9, 2026 1:00 PM GMT", START),
        ("Oct 9, 2026 3:00 PM GMT+2", START),
        ("Oct 9, 2026 6:30 PM GMT+5:30", START),
        ("Oct 9, 2026 9:00 AM UTC-04:00", START),
        ("October 9, 2026 1:00 PM UTC", START),
        ("Oct 9, 2026 1:00 PM", datetime(2026, 10, 9, 13)),
        ("Oct 9, 2026 8:00 AM CDT", datetime(2026, 10, 9, 8)),
        ("Oct 9, 2026 12:15 AM", datetime(2026, 10, 9, 0, 15)),
        ("Oct 9, 2026", date(2026, 10, 9)),
        ("2026-10-09T13:00:00Z", START),
        ("2026-10-09T09:00:00-04:00", START),
        ("2026-10-09", date(2026, 10, 9)),
        ("next Friday", None),
    ],
)
def test_dates_read_as_granola_and_iso_write_them(written: str, read: object) -> None:
    assert moment(written) == read


def test_a_meeting_has_notes_when_one_entry_has_its_whole_title_at_its_time() -> None:
    assert find(entries(answer(held())), meeting(), [meeting()], OWN, None) == "notes"


def test_a_time_with_no_zone_is_in_the_users_zone() -> None:
    berlin = ZoneInfo("Europe/Berlin")
    local = {"text": '<meeting id="a" title="Acme pilot review" date="Oct 9, 2026 3:00 PM">'}

    assert find(entries(local), meeting(), [meeting()], OWN, berlin) == "notes"
    assert find(entries(local), meeting(), [meeting()], OWN, UTC) == "none"


def test_a_text_answer_that_lists_no_meetings_holds_no_notes() -> None:
    text = {"text": "Acme pilot review was on 2026-10-09. Weekly sync is on 2026-10-09 too."}

    assert entries(text) == []
    assert find(entries(text), meeting(), [meeting()], OWN, None) == "none"


def test_last_weeks_meeting_of_the_same_title_is_not_this_ones() -> None:
    last_week = held(start=START - timedelta(days=7))

    assert find(entries(answer(last_week)), meeting(), [meeting()], OWN, None) == "none"


def test_a_title_only_inside_another_is_not_the_meetings() -> None:
    sync = meeting(title="Sync")

    assert find(entries(answer(held("Acme sync review"))), sync, [sync], OWN, None) == "none"
    assert find(entries(answer(held("Acme pilot review prep"))), meeting(), [], OWN, None) == "none"


def test_same_titled_meetings_in_a_day_are_told_apart_by_time_and_guests_or_left_unsure() -> None:
    morning = meeting(start=START - timedelta(hours=4), identity="morning")
    afternoon = meeting(identity="afternoon")
    day = [morning, afternoon]
    early = entries(answer(held(start=morning.start)))
    assert find(early, afternoon, day, OWN, None) == "none"
    assert find(early, morning, day, OWN, None) == "notes"

    acme, globex = meeting(identity="acme"), meeting(guests=("cfo@globex.com",), identity="globex")
    both = entries(answer(held(), held(guests=("cfo@globex.com",))))
    assert find(both, acme, [acme, globex], OWN, None) == "notes"
    assert find(both, globex, [acme, globex], OWN, None) == "notes"

    twin = meeting(identity="twin")
    assert find(entries(answer(held())), acme, [acme, twin], OWN, None) == "unsure"
    by_day = {"text": '<meeting id="a" title="Acme pilot review" date="Oct 9, 2026">'}
    assert find(entries(by_day), afternoon, day, OWN, None) == "unsure"


def test_structured_meetings_with_their_time_are_read_too() -> None:
    listed = {
        "meetings": [
            {
                "id": "not_1",
                "title": "Acme pilot review",
                "meeting_at": "2026-10-09T15:00:00+02:00",
                "attendees": [{"email": "buyer@acme.com"}],
            },
            {"id": "not_2", "title": "Acme pilot review"},
        ]
    }

    [entry] = entries(listed)

    assert entry.when == datetime(2026, 10, 9, 15, tzinfo=timezone(timedelta(hours=2)))
    assert find([entry], meeting(), [meeting()], OWN, None) == "notes"


@pytest.mark.parametrize(
    "bad",
    [
        "2026-02-30",
        "Oct 32, 2026",
        "Oct 9, 2026 25:00",
        "Oct 9, 2026 1:00 PM +99:00",
    ],
)
def test_out_of_range_dates_and_offsets_are_ignored_instead_of_crashing(bad: str) -> None:
    assert moment(bad) is None
    listed = {
        "meetings": [
            {"id": "bad", "title": "Broken date", "date": bad},
            {"id": "ok", "title": "Acme pilot review", "meeting_at": "2026-10-09T13:00:00Z"},
        ]
    }
    [entry] = entries(listed)
    assert entry.title == "Acme pilot review"
    assert entry.when == START
