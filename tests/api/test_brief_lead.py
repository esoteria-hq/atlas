"""How long before a meeting its brief comes, the user's to choose on Routines: 15, 30 or 60
minutes, or the day before, which is what every profile had before the choice (a first meeting
with someone outside the day before, the rest an hour before), so nobody's briefs move unless they
choose."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import brief_passes
from tests.api.rpc import Rpc, RpcError
from tests.api.test_brief_run_now import meeting
from tests.api.test_briefs import wait_documents
from tests.api.test_one_brief_per_meeting import coordinator_decides, pre_briefs
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI

USER = "user@example.com"
TOMORROW = datetime(2026, 10, 10, 15, 0, tzinfo=UTC)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def cadence(rpc: Rpc, routine_id: str) -> str:
    return next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id)["cadence"]


def test_the_lead_and_which_meetings_round_trip_and_only_the_lead_is_written_to_config(
    rpc: Rpc,
) -> None:
    paths.config_file().write_text("# Keep my settings\nbrief_morning_time: '07:30'\n")
    before = rpc.call("brief.settings")
    assert (before["pre_lead"], before["pre_meetings"], before["post_meetings"]) == (
        "day_before",
        "all",
        "all",
    ), "the default is what every profile had before the choice"

    saved = rpc.call(
        "brief.configure",
        {"pre_lead": "15_minutes", "pre_meetings": "external", "post_meetings": "external"},
    )

    read = rpc.call("brief.settings")
    assert saved == read
    assert (read["pre_lead"], read["pre_meetings"], read["post_meetings"]) == (
        "15_minutes",
        "external",
        "external",
    )
    assert read["morning_time"] == "07:30" and read["pre"] is True
    written = paths.config_file().read_text()
    assert yaml.safe_load(written)["brief_pre_lead"] == "15_minutes"
    assert written.startswith("# Keep my settings\nbrief_morning_time: '07:30'\n")
    rpc.call("brief.configure", {"pre_lead": "30_minutes"})
    assert rpc.call("brief.settings")["pre_lead"] == "30_minutes"
    assert paths.config_file().read_text().count("brief_pre_lead:") == 1
    assert rpc.call("brief.settings")["pre_meetings"] == "external", "a lead leaves the rest"


def test_a_lead_atlas_doesnt_offer_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call("brief.configure", {"pre_lead": "45_minutes"})
    assert rpc.call("brief.settings")["pre_lead"] == "day_before"


def test_a_meeting_is_briefed_at_the_lead_the_user_set(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre_lead": "15_minutes"})
    connect_google(rpc, browser, fake_google, USER)
    fake_google.calendar(USER).add(meeting("Team sync", TOMORROW, "dana@example.com"))
    passes = brief_passes(monkeypatch, "premeetings")

    clock.now = TOMORROW - timedelta(minutes=16)
    passes.wait()
    assert pre_briefs() == [], "16 minutes before is before a 15-minute lead"

    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Team sync: Dana has the release notes.")
    clock.now = TOMORROW - timedelta(minutes=14)
    [brief] = wait_documents(rpc, 1)
    assert brief["title"] == "Team sync"


def test_a_lead_in_minutes_briefs_a_first_outside_meeting_at_that_lead_not_the_day_before(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre_lead": "60_minutes"})
    connect_google(rpc, browser, fake_google, USER)
    fake_google.calendar(USER).add(meeting("Acme intro", TOMORROW, "priya@acme.com"))
    passes = brief_passes(monkeypatch, "premeetings")

    clock.now = TOMORROW - timedelta(hours=23, minutes=59)
    passes.wait()
    assert pre_briefs() == [], "only the day-before choice briefs a new prospect a day ahead"

    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Acme intro: Priya runs operations.")
    clock.now = TOMORROW - timedelta(minutes=59)
    [brief] = wait_documents(rpc, 1)
    assert brief["title"] == "Acme intro"


@pytest.mark.parametrize(
    ("settings", "pre", "post"),
    [
        (
            {},
            "The day before a first outside meeting, an hour before the rest",
            "When the transcript is ready",
        ),
        (
            {"pre_meetings": "external", "post_meetings": "external"},
            "The day before a first outside meeting, an hour before other outside meetings",
            "When the transcript of a meeting with someone outside your company is ready",
        ),
        (
            {"pre_lead": "15_minutes", "pre_meetings": "external"},
            "15 minutes before meetings with someone outside your company",
            "When the transcript is ready",
        ),
        ({"pre_lead": "30_minutes"}, "30 minutes before each meeting", None),
        ({"pre_lead": "60_minutes"}, "An hour before each meeting", None),
    ],
)
def test_the_built_in_briefs_cadence_words_follow_their_settings(
    rpc: Rpc, settings: dict[str, str], pre: str, post: str | None
) -> None:
    if settings:
        rpc.call("brief.configure", settings)
    assert cadence(rpc, "brief:pre") == pre
    if post is not None:
        assert cadence(rpc, "brief:post") == post
