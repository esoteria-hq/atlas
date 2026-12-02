"""A chat asks for a meeting's brief by the event_id ListCalendarEvents gives (live 2026-11-09:
GenerateBrief refused Google's id, wanting Atlas's own meeting id, though that meeting's brief
was already written): the brief is made, or the one already written is handed back, and an id of
no meeting on the calendar briefs follow is refused saying where to get one. A calendar that can't
be read, or a cancelled meeting, is refused in the provider's own words, never as an id of no
meeting; a meeting Atlas keeps from another connected account is found by its event_id."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import FakeMeetingTranscriber
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_write_up_actions import written_up
from tests.api.tool_runs import tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_calendar import Event
from tests.waits import until

ACME = Event(
    "acme",
    "Acme call",
    datetime(2026, 10, 10, 15, 0, tzinfo=UTC),
    datetime(2026, 10, 10, 15, 30, tzinfo=UTC),
)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def _documents(rpc: Rpc, count: int) -> list[dict[str, Any]]:
    def listed() -> list[dict[str, Any]] | None:
        documents: list[dict[str, Any]] = rpc.call("document.list")["documents"]
        return documents if len(documents) >= count else None

    return until(listed)


def _ask_by_event_id(
    rpc: Rpc, fake_openai: FakeOpenAI, tool: str, args: dict[str, Any], day: str = "2026-10-10"
) -> None:
    """The chat lists the calendar on `day`, then calls `tool` with the event_id the listing
    gave."""
    fake_openai.reply(ToolCall("ListCalendarEvents", {"start": day}, call_id="list"))
    fake_openai.reply(ToolCall(tool, args, call_id="brief"))
    fake_openai.reply("Here it is.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Give me a brief for my Acme call")
    [listed] = tool_output(fake_openai, "list")["events"]
    assert listed["event_id"] == args["meeting_id"], "the chat passed the listing's event_id"


def test_a_meetings_brief_asked_for_by_its_calendar_event_id_is_the_one_written(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(ACME)
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 26, tzinfo=UTC)
    [first] = _documents(rpc, 1)

    _ask_by_event_id(rpc, fake_openai, "GenerateBrief", {"kind": "pre", "meeting_id": "acme"})

    standing = tool_output(fake_openai, "brief")
    assert (standing.get("document_id"), standing.get("status")) == (first["id"], "completed"), (
        standing
    )
    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [first["id"]]


def test_a_meetings_brief_asked_for_by_its_calendar_event_id_is_written_for_that_meeting(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    days_away = Event(
        "acme",
        "Acme call",
        datetime(2026, 10, 13, 15, 0, tzinfo=UTC),
        datetime(2026, 10, 13, 15, 30, tzinfo=UTC),
    )
    fake_google.calendar("user@example.com").add(days_away)

    _ask_by_event_id(
        rpc, fake_openai, "GenerateBrief", {"kind": "pre", "meeting_id": "acme"}, "2026-10-13"
    )

    made = tool_output(fake_openai, "brief")
    assert "error" not in made, made
    [document] = _documents(rpc, 1)
    assert document["id"] == made["document_id"]
    assert document["kind"] == "pre"
    day = {"start": "2026-10-13T00:00:00Z", "end": "2026-10-14T00:00:00Z"}
    [acme] = rpc.call("calendar.list", day)["meetings"]
    assert document["meeting_id"] == acme["id"]


def test_an_id_of_no_meeting_on_the_calendar_is_refused_naming_where_to_get_one(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    clock.now = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "pre", "meeting_id": "no-such-event"}, call_id="brief")
    )
    fake_openai.reply("I couldn't find that meeting.")
    rpc.submit(rpc.call("session.create")["session_id"], "Brief me for my Acme call")

    error = tool_output(fake_openai, "brief")["error"]
    assert "ListCalendarEvents" in error and "user@example.com" in error, error
    assert "Calendar account on the Calendar page" in error, error


def test_a_meetings_briefs_are_listed_by_its_calendar_event_id(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(ACME)
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 26, tzinfo=UTC)
    [first] = _documents(rpc, 1)

    _ask_by_event_id(rpc, fake_openai, "ReadBrief", {"meeting_id": "acme"})

    listed = tool_output(fake_openai, "brief")["documents"]
    assert [d["id"] for d in listed] == [first["id"]]


DAYS_AWAY = Event(
    "acme",
    "Acme call",
    datetime(2026, 10, 13, 15, 0, tzinfo=UTC),
    datetime(2026, 10, 13, 15, 30, tzinfo=UTC),
    every_week=3,
)
# How the refusal of a meeting not on the calendar briefs follow begins.
NOT_ON = "No brief was made, and none is saved"


def _refusal(rpc: Rpc, fake_openai: FakeOpenAI, meeting_id: str) -> str:
    """What GenerateBrief answered a chat asking for the pre-meeting brief of `meeting_id`."""
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "pre", "meeting_id": meeting_id}, call_id="brief")
    )
    fake_openai.reply("I couldn't make that brief.")
    rpc.submit(rpc.call("session.create")["session_id"], "Brief me for my Acme call")
    return str(tool_output(fake_openai, "brief")["error"])


def _sign_in_gone(google: FakeGoogle) -> None:
    google.revoke_sign_in("user@example.com")


def _server_error(google: FakeGoogle) -> None:
    google.calendar("user@example.com").refuse_reads = 500


@pytest.mark.parametrize(
    ("break_it", "said"),
    [(_sign_in_gone, "needs reconnecting"), (_server_error, "500")],
    ids=["sign-in gone", "server error"],
)
def test_a_calendar_that_cant_be_read_is_refused_in_its_own_words_not_as_no_such_meeting(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    break_it: Callable[[FakeGoogle], None],
    said: str,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    fake_google.calendar("user@example.com").add(DAYS_AWAY)
    break_it(fake_google)

    error = _refusal(rpc, fake_openai, "acme")

    assert "couldn't read user@example.com's calendar" in error and said in error, error
    assert NOT_ON not in error, error


def test_a_cancelled_meeting_is_refused_as_cancelled_not_as_no_such_meeting(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    box = fake_google.calendar("user@example.com")
    box.add(DAYS_AWAY)
    box.cancel("acme_20261020T150000Z")

    error = _refusal(rpc, fake_openai, "acme_20261020T150000Z")

    assert "cancelled" in error and NOT_ON not in error, error


def test_a_meeting_on_another_account_is_refused_saying_no_brief_was_made_for_the_user(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    """Live 2026-11-11 (run 2026-11-11-08-32-42-72772): refused for a meeting on the second
    account, the chat wrote a brief inline twice in two and never said none was saved, since the
    refusal read as a setting to change rather than what didn't happen."""
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, "user@example.com")
    connect_google(rpc, browser, fake_google, "other@example.com")
    fake_google.calendar("other@example.com").add(DAYS_AWAY)

    error = _refusal(rpc, fake_openai, "acme")

    assert error.startswith(NOT_ON), error
    assert "tell the user" in error and "Calendar account on the Calendar page" in error, error


def test_a_write_up_of_another_accounts_meeting_is_found_by_its_event_id(
    rpc: Rpc,
    browser: TestClient,
    client: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    meeting_transcriber: FakeMeetingTranscriber,
) -> None:
    meeting_id, _, read = written_up(
        rpc, browser, client, fake_google, fake_openai, meeting_transcriber
    )
    other = connect_google(rpc, browser, fake_google, "other@example.com")
    rpc.call("calendar.select", {"connection_id": other})
    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "post", "meeting_id": "renewal"}, call_id="brief")
    )
    fake_openai.reply("Here is the write-up.")

    rpc.submit(rpc.call("session.create")["session_id"], "Show me the write-up of the Acme call")

    found = tool_output(fake_openai, "brief")
    assert found.get("document_id") == read["meeting"]["write_up_id"], found
    listed = rpc.call("document.list")["documents"]
    assert [d["id"] for d in listed if d["kind"] == "post"] == [found["document_id"]]
    assert {d["meeting_id"] for d in listed if d["kind"] == "post"} == {meeting_id}
