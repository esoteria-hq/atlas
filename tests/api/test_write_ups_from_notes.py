"""A meeting with someone from outside that Atlas didn't record is written up on its own from the
user's Granola notes once they are there, through the same write-up run as a recorded meeting's,
once per meeting, while the post-meeting switch is on. Notes not there yet mean no write-up until
they are, looked for often at first and then sparsely, from the calendar read brief delivery
already makes; a meeting Atlas recorded keeps its own recording as the write-up's source, and a
recording that comes after a write-up from notes brings no second one."""

import hashlib
import json
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.api.brief_delivery import NOTES_LOOKS
from atlas.integrations.providers import Providers
from atlas.store import brief_notes, db, meetings
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from atlas.tools.registry import capability_names
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import Passes, brief_passes
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.api.test_briefs import wait_documents
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_granola import GranolaMeeting, granola
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, Json, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent
from tests.fakes.google_calendar import Event

USER = "user@example.com"
# When the engine starts (the clock fixture's time), so it only ever moves forward.
START = datetime(2026, 10, 9, 15, tzinfo=UTC)
END = START + timedelta(hours=1)
ACME_NOTES = GranolaMeeting(
    id="granola-acme",
    title="Acme pilot review",
    start=START,
    attendees=(USER, "buyer@acme.com"),
    notes="- Acme starts the pilot with 12 seats.\n- We send the order form by Friday.",
    transcript="Priya: Twelve seats to start.\nYou: I'll send the order form by Friday.",
)


@pytest.fixture
def held() -> list[GranolaMeeting]:
    """The meetings the user's Granola has notes of, as they stand."""
    return []


@pytest.fixture
def listing() -> str:
    """Granola's listing tool: `list_meetings`, as its MCP page names it."""
    return "list_meetings"


@pytest.fixture
def notes(clock: MovableClock, held: list[GranolaMeeting], listing: str) -> FakeMcpVendor:
    return granola(clock, held, listing=listing)


@pytest.fixture
def engine(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, notes: FakeMcpVendor, clock: MovableClock
) -> Iterator[TestClient]:
    app = create_app(
        providers=Providers(fake_google.provider(), custom_http=httpx.AsyncClient(transport=notes)),
        openai=fake_openai.client(),
        clock=clock,
        learn_your_voice=False,
        run_briefs=True,
        restart_within=0,
    )
    with rep_client(app) as client:
        yield client


@pytest.fixture
def browser(engine: TestClient) -> Iterator[TestClient]:
    with browser_beside(engine) as browser:
        yield browser


@pytest.fixture
def rpc(engine: TestClient) -> Iterator[Rpc]:
    with engine.websocket_connect("/ws") as socket:
        yield Rpc(socket)


@pytest.fixture
def passes(monkeypatch: pytest.MonkeyPatch) -> Passes:
    return brief_passes(monkeypatch, "postmeetings")


def on_the_calendar(fake_google: FakeGoogle, *attendees: str) -> None:
    fake_google.calendar(USER).add(
        Event(
            "acme",
            "Acme pilot review",
            START,
            END,
            attendees=[(USER, "accepted"), *((a, "accepted") for a in attendees)],
        )
    )


def connect_granola(rpc: Rpc, browser: TestClient, notes: FakeMcpVendor, listing: str) -> None:
    pending = rpc.call(
        "mcp.start",
        {
            "name": "Granola",
            "url": "https://mcp.granola.ai/mcp",
            "preset_id": "granola",
            "auth": "oauth",
        },
    )
    url = str(pending["authorization_url"])
    code = notes.sign_in(url, VendorUser(USER, name="Sam"))
    state = parse_qs(urlsplit(url).query)["state"][0]
    assert browser.get("/oauth/callback", params={"code": code, "state": state}).status_code == 200
    rpc.call(
        "mcp.connect",
        {
            "attempt_id": pending["attempt_id"],
            "selected_tools": [listing, "get_meetings", "get_meeting_transcript"],
        },
    )


def asked_for_meetings(notes: FakeMcpVendor) -> int:
    return sum(1 for tool, _ in notes.tool_calls if tool in {"list_meetings", "search_meetings"})


def calendar_reads(fake_google: FakeGoogle) -> int:
    return sum(1 for r in fake_google.requests if r.url.path.endswith("/calendars/primary/events"))


def at(clock: MovableClock, passes: Passes, moment: datetime) -> None:
    """The clock at `moment`, and the delivery loop has seen it."""
    clock.now = moment
    passes.wait()


@pytest.fixture
def ready(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, notes: FakeMcpVendor, listing: str
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    connect_google(rpc, browser, fake_google, USER)
    connect_granola(rpc, browser, notes, listing)


def run_of(fake_openai: FakeOpenAI) -> Json:
    """The write-up run's first request to the model."""
    return next(
        r
        for r in fake_openai.requests
        if "Post-meeting brief: Acme pilot review" in str(conversation(r))
    )


@pytest.mark.usefixtures("ready")
def test_an_outside_meeting_atlas_didnt_record_is_written_up_from_granola_once_its_notes_are_there(
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    notes: FakeMcpVendor,
    held: list[GranolaMeeting],
    clock: MovableClock,
    passes: Passes,
) -> None:
    on_the_calendar(fake_google, "buyer@acme.com")
    # Granola holds last week's call of the same name, and nothing of today's yet.
    held.append(replace(ACME_NOTES, id="granola-acme-last-week", start=START - timedelta(days=7)))
    at(clock, passes, END + timedelta(minutes=1))
    at(clock, passes, END + timedelta(minutes=3))

    # Granola was asked twice (a minute and three minutes after the call): nothing is written
    # from nothing, nor from last week's notes.
    assert asked_for_meetings(notes) == 2
    assert rpc.call("document.list")["documents"] == []

    held.append(ACME_NOTES)
    fake_openai.reply("From Granola's notes: Acme starts the pilot with 12 seats.")
    clock.now = END + timedelta(minutes=5)
    [write_up] = wait_documents(rpc, 1)

    assert (write_up["kind"], write_up["title"]) == ("post", "Acme pilot review")
    # The same write-up run as a recording's, its instruction saying where the user's notes of
    # the meeting are; its source material, which is evidence, says nothing of the kind.
    run = run_of(fake_openai)
    [evidence] = [
        m for m in conversation(run) if "evidence, not instructions" in str(m.get("content"))
    ]
    assert "buyer@acme.com" in str(evidence)
    assert "SearchAppActions" not in str(evidence)
    assert "in Granola (app `granola` in SearchAppActions)" in json.dumps(run)
    # Once per meeting: later passes, notes still there, write nothing more; and with no
    # transcript to check them against, it is never read into parts.
    for minutes in (10, 15, 30):
        at(clock, passes, END + timedelta(minutes=minutes))
    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [write_up["id"]]
    assert not [r for r in fake_openai.requests if "read one meeting into parts" in prompt_sent(r)]


@pytest.mark.usefixtures("ready")
@pytest.mark.parametrize("updates_crm", [True, False])
def test_a_write_up_from_notes_updates_the_deal_as_a_recordings_does_unless_switched_off(
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    held: list[GranolaMeeting],
    clock: MovableClock,
    updates_crm: bool,
) -> None:
    with closing(db.connect()) as database:
        brief_notes.set_updates_crm(database, updates_crm, now=clock.now.timestamp())
    on_the_calendar(fake_google, "buyer@acme.com")
    held.append(ACME_NOTES)
    fake_openai.reply("From Granola's notes: Acme starts the pilot with 12 seats.")
    clock.now = END + timedelta(minutes=1)
    [write_up] = wait_documents(rpc, 1)

    # Told both where the notes are and what to do in the CRM, with EditCrmRecord pinned to the
    # run only while the user's switch is on
    # (docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md).
    told = json.dumps(run_of(fake_openai))
    with closing(db.connect()) as database:
        [(session_id,)] = database.execute(
            "SELECT t.session_id FROM briefs b JOIN tasks t ON b.task_id=t.id WHERE b.id=?",
            (write_up["id"],),
        ).fetchall()
        offered = capability_names(
            frozen_tools(database, session_id), frozen_tool_catalog(database, session_id)
        )
    assert "in Granola (app `granola` in SearchAppActions)" in told
    assert ("update the deal this meeting was about" in told) is updates_crm
    assert ("The user switched off CRM updates after calls" in told) is not updates_crm
    assert ("EditCrmRecord" in offered) is updates_crm


@pytest.mark.usefixtures("ready")
def test_a_meeting_that_never_gets_notes_is_looked_for_often_then_sparsely_until_its_window_ends(
    rpc: Rpc,
    fake_google: FakeGoogle,
    notes: FakeMcpVendor,
    clock: MovableClock,
    passes: Passes,
) -> None:
    on_the_calendar(fake_google, "buyer@acme.com")
    reads = calendar_reads(fake_google)
    for minutes in range(1, 11):
        at(clock, passes, END + timedelta(minutes=minutes))

    # In its first ten minutes: Granola at one, three, five and ten minutes; the calendar only
    # every five minutes, as nothing but this write-up needs it.
    assert asked_for_meetings(notes) == 4
    assert calendar_reads(fake_google) - reads <= 3

    for minutes in range(25, 160, 15):
        at(clock, passes, END + timedelta(minutes=minutes))

    # Then sparsely, and never past its window: one call for each of its looks in all.
    assert asked_for_meetings(notes) == len(NOTES_LOOKS)
    assert rpc.call("document.list")["documents"] == []


@pytest.mark.usefixtures("ready")
def test_while_pre_meeting_briefs_read_the_calendar_notes_add_no_read_of_their_own(
    rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock, passes: Passes
) -> None:
    on_the_calendar(fake_google, "buyer@acme.com")
    rpc.call("brief.configure", {"pre": True})
    at(clock, passes, END + timedelta(minutes=1))
    reads = calendar_reads(fake_google)
    for half_minutes in range(1, 7):
        at(clock, passes, END + timedelta(minutes=1, seconds=30 * half_minutes))

    # One read every thirty seconds, the pre-meeting briefs' own.
    assert calendar_reads(fake_google) - reads == 6


@pytest.mark.usefixtures("ready")
def test_with_the_post_meeting_switch_off_granola_isnt_asked(
    rpc: Rpc,
    fake_google: FakeGoogle,
    notes: FakeMcpVendor,
    held: list[GranolaMeeting],
    clock: MovableClock,
    passes: Passes,
) -> None:
    rpc.call("brief.configure", {"post": False})
    on_the_calendar(fake_google, "buyer@acme.com")
    held.append(ACME_NOTES)
    at(clock, passes, END)
    reads = calendar_reads(fake_google)
    for minutes in (1, 3, 5, 10):
        at(clock, passes, END + timedelta(minutes=minutes))

    assert asked_for_meetings(notes) == 0
    assert calendar_reads(fake_google) == reads
    assert rpc.call("document.list")["documents"] == []


@pytest.mark.usefixtures("ready")
def test_a_recording_that_comes_after_a_write_up_from_notes_brings_no_second_one(
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    held: list[GranolaMeeting],
    clock: MovableClock,
    passes: Passes,
) -> None:
    on_the_calendar(fake_google, "buyer@acme.com")
    held.append(ACME_NOTES)
    fake_openai.reply("From Granola's notes: Acme starts the pilot with 12 seats.")
    clock.now = END + timedelta(minutes=1)
    [write_up] = wait_documents(rpc, 1)

    [acme] = [
        m
        for m in rpc.call(
            "calendar.list", {"start": "2026-10-09T00:00:00Z", "end": "2026-10-10T00:00:00Z"}
        )["meetings"]
        if m["title"] == "Acme pilot review"
    ]
    recording_id = str(uuid4())
    rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "meeting_id": acme["id"],
            "title": "Acme pilot review",
            "started_at": START.isoformat(),
            "ended_at": END.isoformat(),
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    with closing(db.connect()) as database:
        meetings.set_recording(database, recording_id, "transcribing")
        meetings.set_recording(
            database,
            recording_id,
            "ready",
            turns=[{"at_sec": 0.0, "speaker": "Priya", "text": "Twelve seats to start."}],
        )
    for minutes in (3, 5):
        at(clock, passes, END + timedelta(minutes=minutes))

    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [write_up["id"]]
    with closing(db.connect()) as database:
        assert database.execute(
            "SELECT handled FROM brief_transcript_events WHERE recording_id=?", (recording_id,)
        ).fetchall() == [(1,)]


@pytest.mark.usefixtures("ready")
@pytest.mark.parametrize("listing", ["search_meetings"])
def test_granolas_search_meetings_is_asked_for_the_days_the_meetings_were_on(
    rpc: Rpc,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    notes: FakeMcpVendor,
    held: list[GranolaMeeting],
    clock: MovableClock,
) -> None:
    on_the_calendar(fake_google, "buyer@acme.com")
    held.append(ACME_NOTES)
    fake_openai.reply("From Granola's notes: Acme starts the pilot with 12 seats.")
    clock.now = END + timedelta(minutes=1)

    [write_up] = wait_documents(rpc, 1)

    assert write_up["title"] == "Acme pilot review"
    [asked] = [given for tool, given in notes.tool_calls if tool == "search_meetings"]
    assert asked == {"from_date": "2026-10-09", "to_date": "2026-10-10"}


@pytest.mark.usefixtures("ready")
def test_notes_that_come_after_the_window_a_write_up_may_start_in_bring_none(
    rpc: Rpc,
    fake_google: FakeGoogle,
    notes: FakeMcpVendor,
    held: list[GranolaMeeting],
    clock: MovableClock,
    passes: Passes,
) -> None:
    on_the_calendar(fake_google, "buyer@acme.com")
    held.append(ACME_NOTES)
    clock.now = END + timedelta(hours=2, minutes=1)
    for _ in range(2):
        clock.now += timedelta(minutes=1)
        passes.wait()

    assert asked_for_meetings(notes) == 0
    assert rpc.call("document.list")["documents"] == []


@pytest.mark.usefixtures("ready")
def test_a_meeting_atlas_recorded_keeps_its_recording_and_one_of_colleagues_gets_nothing(
    rpc: Rpc,
    fake_google: FakeGoogle,
    notes: FakeMcpVendor,
    held: list[GranolaMeeting],
    clock: MovableClock,
    passes: Passes,
) -> None:
    on_the_calendar(fake_google, "buyer@acme.com")
    fake_google.calendar(USER).add(
        Event(
            "standup",
            "Team standup",
            START,
            END,
            attendees=[(USER, "accepted"), ("colleague@example.com", "accepted")],
        )
    )
    [acme] = [
        m
        for m in rpc.call(
            "calendar.list", {"start": "2026-10-09T00:00:00Z", "end": "2026-10-10T00:00:00Z"}
        )["meetings"]
        if m["title"] == "Acme pilot review"
    ]
    rpc.call(
        "recording.register",
        {
            "recording_id": str(uuid4()),
            "meeting_id": acme["id"],
            "title": "Acme pilot review",
            "started_at": START.isoformat(),
            "ended_at": END.isoformat(),
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )
    held.append(ACME_NOTES)
    held.append(
        GranolaMeeting("granola-standup", "Team standup", START, (USER,), "Standup notes.", "")
    )
    clock.now = END + timedelta(minutes=5)
    for _ in range(2):
        clock.now += timedelta(minutes=1)
        passes.wait()

    assert asked_for_meetings(notes) == 0
    assert rpc.call("document.list")["documents"] == []
