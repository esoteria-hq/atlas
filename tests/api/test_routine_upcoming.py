"""What runs in the next days, as Routines' Coming up shows it (`routine.upcoming`): each on
routine's scheduled runs, each morning brief, and each pre-meeting brief by its meeting, at the time
the brief loop would write it, grouped by the user's day."""

import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api import routine_upcoming
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import brief_passes
from tests.api.rpc import Rpc, RpcError
from tests.api.test_brief_run_now import meeting
from tests.api.test_briefs import wait_documents
from tests.api.test_one_brief_per_meeting import coordinator_decides, pre_briefs
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.fakes.holds import Hold
from tests.waits import until

type Json = dict[str, Any]

USER = "user@example.com"
# The fixture clock's now, 2026-10-09 15:00 UTC, is 08:00 that Friday in Los Angeles.
LOS_ANGELES = "America/Los_Angeles"


def at(day: int, hour: int, minute: int = 0, zone: str = "UTC") -> float:
    return datetime(2026, 10, day, hour, minute, tzinfo=ZoneInfo(zone)).timestamp()


def runs(answer: Json) -> list[tuple[str, float, str, str | None]]:
    """Each run as (its day, when, its routine's name, its meeting's title)."""
    return [
        (day["date"], run["at"], run["name"], run["meeting"] and run["meeting"]["title"])
        for day in answer["days"]
        for run in day["runs"]
    ]


def save(rpc: Rpc, name: str, trigger: Json) -> str:
    return rpc.call("routine.save", {"name": name, "instruction": name, "trigger": trigger})[
        "routine"
    ]["id"]


def test_scheduled_runs_fall_under_the_users_day_not_the_routines_or_utcs(rpc: Rpc) -> None:
    config.save_rep_timezone(LOS_ANGELES)
    rpc.call("brief.configure", {"morning": False, "pre": False})
    save(rpc, "Evening wrap", {"kind": "schedule", "cron": "30 17 * * *"})
    save(rpc, "Tokyo open", {"kind": "schedule", "cron": "0 9 * * *", "timezone": "Asia/Tokyo"})

    answer = rpc.call("routine.upcoming", {"days": 3})

    assert answer["timezone"] == LOS_ANGELES
    assert runs(answer) == [
        ("2026-10-09", at(9, 17, 0, LOS_ANGELES), "Tokyo open", None),
        ("2026-10-09", at(9, 17, 30, LOS_ANGELES), "Evening wrap", None),
        ("2026-10-10", at(10, 17, 0, LOS_ANGELES), "Tokyo open", None),
        ("2026-10-10", at(10, 17, 30, LOS_ANGELES), "Evening wrap", None),
        ("2026-10-11", at(11, 17, 0, LOS_ANGELES), "Tokyo open", None),
        ("2026-10-11", at(11, 17, 30, LOS_ANGELES), "Evening wrap", None),
    ], "17:30 in Los Angeles is the next day in UTC; 09:00 in Tokyo is the day before"
    assert {run["kind"] for day in answer["days"] for run in day["runs"]} == {"routine"}


def test_a_routine_that_is_off_or_ended_is_left_out_and_a_one_off_shows_once(
    rpc: Rpc, clock: MovableClock
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    paused = save(rpc, "Paused digest", {"kind": "schedule", "cron": "0 9 * * *"})
    rpc.call("routine.set", {"routine_id": paused, "enabled": False})
    save(rpc, "Call the bank", {"kind": "once", "at": at(10, 11)})
    rpc.call(
        "routine.save",
        {
            "name": "Until Sunday",
            "instruction": "Until Sunday",
            "trigger": {"kind": "schedule", "cron": "0 12 * * *"},
            "ends_at": at(11, 13),
        },
    )
    save(rpc, "New deal", {"kind": "event", "source": "custom.webhook"})

    answer = rpc.call("routine.upcoming", {"days": 7})

    assert runs(answer) == [
        ("2026-10-10", at(10, 11), "Call the bank", None),
        ("2026-10-10", at(10, 12), "Until Sunday", None),
        ("2026-10-11", at(11, 12), "Until Sunday", None),
    ], "nothing of a paused routine, nothing after an end date, no time for an app's event"


def test_a_routine_running_all_day_lists_its_first_runs_each_day_and_says_it_runs_more(
    rpc: Rpc,
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    watch = save(rpc, "Watch the inbox", {"kind": "schedule", "cron": "*/5 * * * *"})
    save(rpc, "Daily digest", {"kind": "schedule", "cron": "0 20 * * *"})

    [today, tomorrow] = rpc.call("routine.upcoming", {"days": 2})["days"]

    assert [(r["at"], r["name"]) for r in today["runs"]] == [
        (at(9, 15, 5), "Watch the inbox"),
        (at(9, 15, 10), "Watch the inbox"),
        (at(9, 15, 15), "Watch the inbox"),
        (at(9, 15, 20), "Watch the inbox"),
        (at(9, 20), "Daily digest"),
    ]
    assert [(r["at"], r["name"]) for r in tomorrow["runs"]][0] == (at(10, 0), "Watch the inbox")
    assert len(tomorrow["runs"]) == 5
    assert today["more_of"] == tomorrow["more_of"] == [watch]


def test_the_morning_brief_comes_every_day_at_its_time_weekends_included(rpc: Rpc) -> None:
    config.save_rep_timezone(LOS_ANGELES)
    rpc.call("brief.configure", {"morning": True, "morning_time": "07:30", "pre": False})

    answer = rpc.call("routine.upcoming", {"days": 4})

    assert runs(answer) == [
        ("2026-10-10", at(10, 7, 30, LOS_ANGELES), "Morning brief", None),
        ("2026-10-11", at(11, 7, 30, LOS_ANGELES), "Morning brief", None),
        ("2026-10-12", at(12, 7, 30, LOS_ANGELES), "Morning brief", None),
    ], "today's 07:30 has passed at 08:00; Saturday and Sunday keep theirs"
    assert {r["kind"] for d in answer["days"] for r in d["runs"]} == {"morning"}
    rpc.call("brief.configure", {"morning": False})
    assert rpc.call("routine.upcoming", {"days": 4})["days"] == []


def calendar(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, *events: Event) -> None:
    connect_google(rpc, browser, fake_google, USER)
    fake_google.calendar(USER).add(*events)


def test_each_meeting_gets_its_brief_at_the_users_lead_and_outside_only_leaves_colleagues_out(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre_lead": "30_minutes"})
    sync = meeting("Team sync", datetime(2026, 10, 12, 16, 0, tzinfo=UTC), "dana@example.com")
    skipped = datetime(2026, 10, 12, 18, 0, tzinfo=UTC)
    declined = Event(
        "skipped",
        "Skipped",
        skipped,
        skipped + timedelta(hours=1),
        [(USER, "declined")],
        "dana@example.com",
    )
    offsite = Event(
        "offsite",
        "Offsite",
        datetime(2026, 10, 13, tzinfo=UTC),
        datetime(2026, 10, 14, tzinfo=UTC),
        [("priya@acme.com", "accepted")],
        all_day=True,
    )
    calendar(
        rpc,
        browser,
        fake_google,
        meeting("Acme renewal", datetime(2026, 10, 10, 15, 0, tzinfo=UTC), "priya@acme.com"),
        sync,
        declined,
        offsite,
    )

    every = rpc.call("routine.upcoming", {"days": 7})
    rpc.call("brief.configure", {"pre_meetings": "external"})
    outside = rpc.call("routine.upcoming", {"days": 7})

    assert runs(every) == [
        ("2026-10-10", at(10, 14, 30), "Pre-meeting brief", "Acme renewal"),
        ("2026-10-12", at(12, 15, 30), "Pre-meeting brief", "Team sync"),
    ], "half an hour before each accepted meeting; none for a declined or all-day one"
    assert runs(outside) == [("2026-10-10", at(10, 14, 30), "Pre-meeting brief", "Acme renewal")]
    [run] = outside["days"][0]["runs"]
    assert (run["kind"], run["routine_id"]) == ("pre_meeting", "brief:pre")
    assert run["meeting"]["id"]
    rpc.call("brief.configure", {"pre": False})
    assert rpc.call("routine.upcoming", {"days": 7})["days"] == []


def test_the_day_before_rule_briefs_a_first_outside_meeting_a_day_ahead_and_the_rest_an_hour(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    rpc.call("brief.configure", {"morning": False})
    calendar(
        rpc,
        browser,
        fake_google,
        meeting("Acme intro", datetime(2026, 10, 12, 10, 0, tzinfo=UTC), "priya@acme.com"),
        meeting("Team sync", datetime(2026, 10, 12, 16, 0, tzinfo=UTC), "dana@example.com"),
        meeting("Globex intro", datetime(2026, 10, 16, 9, 0, tzinfo=UTC), "sam@globex.com"),
    )

    answer = rpc.call("routine.upcoming", {"days": 7})

    assert runs(answer) == [
        ("2026-10-11", at(11, 10), "Pre-meeting brief", "Acme intro"),
        ("2026-10-12", at(12, 15), "Pre-meeting brief", "Team sync"),
        ("2026-10-15", at(15, 9), "Pre-meeting brief", "Globex intro"),
    ], "a meeting just past the week whose brief comes the day before is still in it"


def test_a_calendar_atlas_cant_read_is_said_and_its_briefs_are_not_guessed(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    rpc.call("brief.configure", {"morning": False})
    calendar(
        rpc,
        browser,
        fake_google,
        meeting("Acme intro", datetime(2026, 10, 12, 10, 0, tzinfo=UTC), "priya@acme.com"),
    )
    assert rpc.call("routine.upcoming", {"days": 7})["calendar_unread"] is False

    fake_google.revoke_sign_in(USER)
    clock.now += timedelta(seconds=routine_upcoming.CALENDAR_LISTED_FOR_SECONDS)
    unread = rpc.call("routine.upcoming", {"days": 7})
    rpc.call("brief.configure", {"pre": False})
    briefs_off = rpc.call("routine.upcoming", {"days": 7})

    assert (unread["calendar_unread"], runs(unread)) == (True, [])
    assert briefs_off["calendar_unread"] is False, "with pre-meeting briefs off it isn't read"


def test_a_slow_calendar_is_said_unread_at_the_cap_and_its_one_listing_is_reused(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routine_upcoming, "CALENDAR_WITHIN_SECONDS", 0.2)
    rpc.call("brief.configure", {"morning": False})
    calendar(
        rpc,
        browser,
        fake_google,
        meeting("Acme intro", datetime(2026, 10, 12, 10, 0, tzinfo=UTC), "priya@acme.com"),
    )
    listed = len(fake_google.calendar_reads(USER))
    slow = Hold()
    fake_google.calendar_list_hold = slow
    unheld = threading.Timer(3.0, slow.release)
    unheld.start()

    began = time.monotonic()
    waited = rpc.call("routine.upcoming", {"days": 7})
    took = time.monotonic() - began
    unheld.cancel()
    slow.release()
    until(lambda: not rpc.call("routine.upcoming", {"days": 7})["calendar_unread"])
    again = rpc.call("routine.upcoming", {"days": 7})

    assert (waited["calendar_unread"], runs(waited), took < 2) == (True, [], True)
    assert runs(again) == [("2026-10-11", at(11, 10), "Pre-meeting brief", "Acme intro")]
    assert len(fake_google.calendar_reads(USER)) - listed == 1, "one listing, reused"


@pytest.mark.parametrize("days", [0, 15])
def test_days_outside_one_to_fourteen_are_refused(rpc: Rpc, days: int) -> None:
    with pytest.raises(RpcError):
        rpc.call("routine.upcoming", {"days": days})


class TestTheBriefLoopAgrees:
    @pytest.fixture
    def app_options(self) -> dict[str, Any]:
        return {"run_briefs": True}

    def test_the_loop_writes_each_pre_meeting_brief_when_upcoming_says(
        self,
        rpc: Rpc,
        browser: TestClient,
        fake_google: FakeGoogle,
        fake_openai: FakeOpenAI,
        clock: MovableClock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        rpc.call("brief.configure", {"morning": False})
        calendar(
            rpc,
            browser,
            fake_google,
            meeting("Team sync", datetime(2026, 10, 10, 15, 0, tzinfo=UTC), "dana@example.com"),
            meeting("Acme intro", datetime(2026, 10, 10, 17, 0, tzinfo=UTC), "priya@acme.com"),
        )
        passes = brief_passes(monkeypatch, "premeetings")

        coming = [r for d in rpc.call("routine.upcoming", {"days": 2})["days"] for r in d["runs"]]

        assert [(r["meeting"]["title"], r["at"]) for r in coming] == [
            ("Acme intro", at(9, 17)),
            ("Team sync", at(10, 14)),
        ]
        for written, run in enumerate(coming, start=1):
            clock.now = datetime.fromtimestamp(run["at"] - 60, UTC)
            passes.wait()
            assert len(pre_briefs()) == written - 1, f"a minute before {run['meeting']['title']}"
            coordinator_decides(fake_openai, "ShowReport")
            fake_openai.reply(f"{run['meeting']['title']}: prepared.")
            clock.now = datetime.fromtimestamp(run["at"], UTC)
            documents = wait_documents(rpc, written)
            assert run["meeting"]["title"] in {d["title"] for d in documents}
        assert rpc.call("routine.upcoming", {"days": 2})["days"] == [], "each brief is written"
