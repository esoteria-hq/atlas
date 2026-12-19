"""A brief Atlas couldn't start in its window or couldn't finish is a Stuck card with Try again, a
finished brief rings once with a message notice, and losing the calendar meeting briefs read is one
Stuck card."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.api import brief_delivery
from atlas.store import briefs, db, meetings, sessions, tasks
from tests.api.google_accounts import connect_google
from tests.api.loop_passes import Passes, notifications_of
from tests.api.rpc import Rpc
from tests.api.test_briefs import wait_documents
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.waits import until

USER = "user@example.com"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


@pytest.fixture
def passes(monkeypatch: pytest.MonkeyPatch) -> Passes:
    return Passes(monkeypatch, "atlas.api.brief_delivery.morning")


def needing(rpc: Rpc) -> list[dict[str, Any]]:
    return [c for c in rpc.call("execution.list")["cards"] if c["needs_you"]]


def busy_task(now: float) -> str:
    with closing(db.connect()) as database:
        sessions.create_session(database, "busy", source="chat", model="gpt-5", now=now)
        message = sessions.add_message(database, "busy", sessions.Message("user", "Busy"), now=now)
        task = tasks.begin(
            database,
            session_id="busy",
            message_id=message,
            instruction="Busy",
            trigger="chat",
            toolset="chat",
            owner="elsewhere",
            now=now,
        )
        tasks.finish(database, task, "waiting", now=now, wait_reason="mailboxes")
        return task.id


def test_a_morning_brief_that_could_not_start_in_its_window_is_stuck_until_tried_again(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, passes: Passes
) -> None:
    paths.config_file().write_text("execution:\n  queued_tasks: 1\n")
    config.save_rep_timezone("Asia/Kolkata")
    busy = busy_task(clock().timestamp())
    clock.now = datetime(2026, 10, 10, 0, 0, tzinfo=UTC)
    passes.wait()
    clock.now = datetime(2026, 10, 10, 0, 31, tzinfo=UTC)
    passes.wait()
    assert needing(rpc) == [] and rpc.call("document.list")["documents"] == []

    clock.now = datetime(2026, 10, 10, 2, 31, tzinfo=UTC)
    [card] = until(lambda: needing(rpc))
    assert card["routine_id"] == "brief:morning"
    assert card["task"]["wait_reason"] == "try-again"
    assert "too much other work was waiting" in card["task"]["result"]
    assert "too much other work was waiting" in card["stuck"]["reason"]
    assert card["stuck"]["fix"] == "try_again"
    assert notifications_of(card["id"]) == 1
    assert fake_openai.requests == []

    rpc.call("task.stop", {"task_id": busy})
    fake_openai.reply("Morning on October 10.")
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"]
    [document] = wait_documents(rpc, 1)
    assert document["for_date"] == "2026-10-10" and document["task_id"] == card["id"]
    until(lambda: not needing(rpc))
    until(lambda: notifications_of(card["id"]) == 2)
    notified = rpc.call("notification.claim", {"device_id": "brief-device"})["notifications"]
    assert [n["kind"] for n in notified if n["task_id"] == card["id"]] == ["message"]


def test_a_morning_brief_missed_while_atlas_was_not_running_is_stuck(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, passes: Passes
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    passes.wait()
    assert rpc.call("execution.list")["cards"] == []
    clock.now = datetime(2026, 10, 10, 0, 0, tzinfo=UTC)
    passes.wait()
    clock.now = datetime(2026, 10, 10, 3, 0, tzinfo=UTC)
    [card] = until(lambda: needing(rpc))
    assert "Atlas wasn't running then" in card["task"]["result"]
    assert fake_openai.requests == []


def test_a_write_up_that_fails_is_stuck_and_the_meeting_says_so_until_tried_again(
    rpc: Rpc, client: TestClient, fake_openai: FakeOpenAI
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre": False})
    recording_id = str(uuid4())
    meeting_id = rpc.call(
        "recording.register",
        {
            "recording_id": recording_id,
            "title": "Buyer call",
            "started_at": "2026-10-09T13:00:00Z",
            "ended_at": "2026-10-09T14:00:00Z",
            "sha256": hashlib.sha256(b"audio").hexdigest(),
        },
    )["recording"]["meeting_id"]

    def write_up_state() -> str:
        return rpc.call("meeting.get", {"meeting_id": meeting_id})["meeting"]["write_up_state"]

    fake_openai.fail(400, "invalid_request_error")
    assert client.put(f"/recordings/{recording_id}/audio", content=b"audio").status_code == 200
    until(lambda: write_up_state() == "failed")
    [card] = until(lambda: needing(rpc))
    assert card["task"]["wait_reason"] == "try-again"
    assert "Atlas couldn't finish writing" in card["task"]["result"]
    assert notifications_of(card["id"]) == 1

    fake_openai.reply("Quote promised for Friday; owner unresolved.")
    again = rpc.call("write_up.rewrite", {"recording_id": recording_id})
    assert again["task_id"] == card["id"]
    until(lambda: write_up_state() == "ready")
    [document] = wait_documents(rpc, 1)
    assert document["kind"] == "post"
    until(lambda: notifications_of(card["id"]) == 2)
    notified = rpc.call("notification.claim", {"device_id": "brief-device"})["notifications"]
    assert [n["kind"] for n in notified if n["task_id"] == card["id"]] == ["message"]


def test_a_pre_meeting_brief_that_fails_says_so_on_the_meeting_and_tries_again(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    fake_google.calendar(USER).add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    fake_openai.fail(400, "invalid_request_error")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    [card] = until(lambda: needing(rpc))
    meeting = rpc.call(
        "calendar.list",
        {"start": clock.now.isoformat(), "end": (clock.now + timedelta(days=2)).isoformat()},
    )["meetings"][0]
    assert meeting["brief_state"] == "failed"
    fake_openai.reply("Preparation for Acme.")
    again = rpc.call("brief.generate", {"kind": "pre", "meeting_id": meeting["id"]})
    assert again["task_id"] == card["id"]
    [document] = wait_documents(rpc, 1)
    assert document["meeting_id"] == meeting["id"]


def test_a_pre_meeting_brief_the_queue_kept_out_until_the_meeting_is_near_is_stuck(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    paths.config_file().write_text("execution:\n  queued_tasks: 1\n")
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    busy_task(clock().timestamp())
    fake_google.calendar(USER).add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    assert until(lambda: rpc.call("calendar.list", _window(clock))["meetings"])
    assert needing(rpc) == []
    clock.now = datetime(2026, 10, 10, 14, 57, tzinfo=UTC)
    [card] = until(lambda: needing(rpc))
    assert card["stuck"]["fix"] == "try_again"
    assert "Acme call" in card["stuck"]["reason"]
    assert "too much other work was waiting" in card["stuck"]["reason"]
    assert fake_openai.requests == []


def _window(clock: MovableClock) -> dict[str, str]:
    return {"start": clock.now.isoformat(), "end": (clock.now + timedelta(days=2)).isoformat()}


def connected_calendar(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI, clock: Any
) -> str:
    rpc.call("brief.configure", {"morning": False})
    account = connect_google(rpc, browser, fake_google, USER)
    fake_google.calendar(USER).add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation for Acme.")
    clock.now = datetime(2026, 10, 10, 14, 1, tzinfo=UTC)
    wait_documents(rpc, 1)
    return account


def test_a_removed_calendar_is_one_stuck_card_until_a_calendar_is_back(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
) -> None:
    account = connected_calendar(rpc, browser, fake_google, fake_openai, clock)
    rpc.call("connection.remove", {"connection_id": account})
    [card] = until(lambda: needing(rpc))
    assert card["title"] == "Meeting briefs need your calendar"
    assert card["task"]["wait_reason"] == "connect"
    assert (card["stuck"]["fix"], card["stuck"]["connector"]) == ("connect", "google")
    assert card["stuck"]["reason"].startswith("Atlas writes a brief before each meeting")
    passes.wait()
    assert [c["id"] for c in needing(rpc)] == [card["id"]]
    assert notifications_of(card["id"]) == 1
    again = connect_google(rpc, browser, fake_google, USER)
    until(lambda: needing(rpc) == [])
    passes.wait()
    assert pre_briefs() == [("Acme call", 0)]
    assert len(fake_openai.requests) == 1
    with closing(db.connect()) as database:
        assert briefs.prepared(database, again, "acme")


def test_a_meeting_over_before_the_calendar_came_back_keeps_its_brief(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
) -> None:
    account = connected_calendar(rpc, browser, fake_google, fake_openai, clock)
    clock.now = datetime(2026, 10, 10, 16, 30, tzinfo=UTC)
    rpc.call("connection.remove", {"connection_id": account})
    until(lambda: needing(rpc))
    connect_google(rpc, browser, fake_google, USER)
    until(lambda: needing(rpc) == [])
    passes.wait()
    assert pre_briefs() == [("Acme call", 0)]


def test_a_meeting_moved_while_its_calendar_was_away_is_briefed_again(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
) -> None:
    account = connected_calendar(rpc, browser, fake_google, fake_openai, clock)
    rpc.call("connection.remove", {"connection_id": account})
    until(lambda: needing(rpc))
    fake_google.calendar(USER).move(
        "acme",
        datetime(2026, 10, 10, 14, 31, tzinfo=UTC),
        datetime(2026, 10, 10, 15, 31, tzinfo=UTC),
    )
    fake_openai.reply("Preparation for the earlier Acme call.")
    connect_google(rpc, browser, fake_google, USER)
    until(lambda: pre_briefs() == [("Acme call", 1), ("Acme call", 0)])
    until(
        lambda: (
            [d["preview"] for d in rpc.call("document.list")["documents"]]
            == ["Preparation for the earlier Acme call."]
        )
    )


def test_another_account_back_briefs_its_own_meetings(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
) -> None:
    account = connected_calendar(rpc, browser, fake_google, fake_openai, clock)
    rpc.call("connection.remove", {"connection_id": account})
    until(lambda: needing(rpc))
    fake_google.calendar("other@example.com").add(
        Event(
            "acme",
            "Acme call",
            datetime(2026, 10, 10, 15, 1, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 1, tzinfo=UTC),
        )
    )
    fake_openai.reply("Preparation for Acme, from the other calendar.")
    connect_google(rpc, browser, fake_google, "other@example.com")
    until(lambda: pre_briefs() == [("Acme call", 1), ("Acme call", 0)])


def test_the_calendar_card_names_the_provider_of_a_calendar_since_removed(
    database_in_memory: sqlite3.Connection,
) -> None:
    meetings.save_meeting(
        database_in_memory,
        {"title": "Acme call", "start": "2026-10-10T15:00:00+00:00", "attendees": []},
        connection_id="removed",
        calendar_id="primary",
        event_id="acme",
        account="microsoft:user@example.com",
    )
    assert brief_delivery.calendar_provider(database_in_memory) == "microsoft"


def pre_briefs() -> list[tuple[str, int]]:
    with closing(db.connect()) as database:
        return [
            (json.loads(snapshot)["title"], stale)
            for snapshot, stale in database.execute(
                "SELECT m.snapshot, b.stale FROM briefs b JOIN meetings m ON m.id=b.meeting_id"
                " WHERE b.kind='pre' ORDER BY b.created_at, b.rowid"
            )
        ]


def test_a_calendar_atlas_lost_access_to_is_its_connection_stuck_card(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
) -> None:
    connected_calendar(rpc, browser, fake_google, fake_openai, clock)
    fake_google.revoke_sign_in(USER)
    clock.now += timedelta(seconds=31)
    [card] = until(lambda: needing(rpc))
    assert card["title"] == "Google stopped letting Atlas in"
    clock.now += timedelta(seconds=31)
    passes.wait()
    assert [c["id"] for c in needing(rpc)] == [card["id"]]


def test_calendar_disconnect_reconnect_flap_does_not_spam_duplicate_cards(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    passes: Passes,
) -> None:
    account = connected_calendar(rpc, browser, fake_google, fake_openai, clock)
    rpc.call("connection.remove", {"connection_id": account})
    [first] = until(lambda: needing(rpc))
    assert first["title"] == "Meeting briefs need your calendar"

    clock.now += timedelta(minutes=3)
    again = connect_google(rpc, browser, fake_google, USER)
    until(lambda: needing(rpc) == [])

    clock.now += timedelta(minutes=4)
    rpc.call("connection.remove", {"connection_id": again})
    passes.wait()
    assert needing(rpc) == []

    clock.now += timedelta(minutes=29)
    passes.wait()
    assert needing(rpc) == []
    with closing(db.connect()) as database:
        count = database.execute(
            "SELECT COUNT(*) FROM execution_cards WHERE origin_kind='connection' AND origin_id=?",
            ("calendar",),
        ).fetchone()[0]
    assert count == 1

    clock.now += timedelta(minutes=35)
    [reopened] = until(lambda: needing(rpc))
    assert reopened["title"] == "Meeting briefs need your calendar"
    assert reopened["id"] != first["id"]
