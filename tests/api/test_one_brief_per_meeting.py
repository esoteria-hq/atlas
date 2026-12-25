"""A meeting gets one brief, a repeating one is briefed against its last brief and kept out of
Documents when Atlas judges nothing new, and a recording made during a calendar meeting is
written up under that meeting's name."""

import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.loop_passes import brief_passes
from tests.api.rpc import Rpc
from tests.api.test_briefs import wait_documents
from tests.api.tool_runs import tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_calendar import Event
from tests.fakes.holds import Hold
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD, until

USER = "rowan@example.com"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": True}


def catch_up(fake_google: FakeGoogle, day: int) -> datetime:
    start = datetime(2026, 11, 10, 15, tzinfo=UTC) + timedelta(days=day)
    fake_google.calendar(USER).add(
        Event(
            f"catch-up-{day}",
            "Daily Catch-Up",
            start,
            start + timedelta(hours=1),
            attendees=[(USER, "accepted"), ("sasha@example.com", "accepted")],
        )
    )
    return start


def pre_briefs() -> list[tuple[str, str]]:
    from contextlib import closing

    from atlas.store import db

    with closing(db.connect()) as database:
        return database.execute(
            "SELECT occurrence, starts_at FROM briefs WHERE kind='pre' ORDER BY created_at"
        ).fetchall()


def decided(task_id: str) -> str | None:
    from contextlib import closing

    from atlas.store import db

    with closing(db.connect()) as database:
        row = database.execute(
            "SELECT decision FROM coordinator_reports WHERE task_id=? AND decision IS NOT NULL",
            (task_id,),
        ).fetchone()
    return row[0] if row else None


def wait_decided(task_id: str) -> str:
    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end:
        if decision := decided(task_id):
            return decision
        time.sleep(0.05)
    raise AssertionError(f"The Coordinator never decided {task_id}")


def coordinator_completed(task_id: str) -> bool:
    from contextlib import closing

    from atlas.store import db

    with closing(db.connect()) as database:
        return (
            database.execute(
                "SELECT 1 FROM coordinator_reports r JOIN tasks t ON t.id=r.claimed_by "
                "WHERE r.task_id=? AND t.toolset='coordinator' AND t.status='completed'",
                (task_id,),
            ).fetchone()
            is not None
        )


def newest_pre_task() -> str:
    from contextlib import closing

    from atlas.store import db

    with closing(db.connect()) as database:
        return database.execute(
            "SELECT task_id FROM briefs WHERE kind='pre' ORDER BY created_at DESC LIMIT 1"
        ).fetchone()[0]


def coordinator_decides(fake_openai: FakeOpenAI, tool: str, **more: object) -> None:
    fake_openai.reply(ToolCall(tool, {"report": 1, **more}), when=is_coordinator_call)
    fake_openai.reply("Decided.", when=is_coordinator_call)


def test_a_repeating_meeting_is_briefed_against_its_last_brief_and_a_dropped_one_isnt_listed(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    starts = [catch_up(fake_google, day) for day in range(3)]

    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Catch-up: main is red; ask Sasha about the launch.")
    clock.now = starts[0] - timedelta(minutes=59)
    [first] = wait_documents(rpc, 1)

    coordinator_decides(fake_openai, "DropReport", reason="Nothing new since yesterday's brief.")
    fake_openai.reply("Nothing new since yesterday's catch-up brief.")
    asked = len(fake_openai.requests)
    clock.now = starts[1] - timedelta(minutes=59)
    quiet = wait_task_after(first["task_id"])
    until(lambda: len(fake_openai.requests) > asked)
    assert "Catch-up: main is red; ask Sasha about the launch." in str(
        conversation(fake_openai.requests[-1])
    ), "the brief run reads the last brief of this meeting"
    assert wait_decided(quiet) == "drop"
    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [first["id"]]

    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Sasha moved the launch to Friday; settle the release notes tonight.")
    asked = len(fake_openai.requests)
    clock.now = starts[2] - timedelta(minutes=59)
    news = wait_task_after(quiet)
    until(lambda: len(fake_openai.requests) > asked)
    assert "Catch-up: main is red" in str(conversation(fake_openai.requests[-1])), (
        "the last brief the user was given, not the one dropped"
    )
    assert wait_decided(news) == "show"
    [listed] = wait_documents(rpc, 1)
    assert listed["task_id"] == news
    assert listed["title"] == "Daily Catch-Up"


def test_a_repeating_meetings_brief_that_finds_nothing_new_is_quiet_and_reaches_no_one(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    starts = [catch_up(fake_google, day) for day in range(2)]
    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Catch-up: main is red; ask Sasha about the launch.")
    clock.now = starts[0] - timedelta(minutes=59)
    [first] = wait_documents(rpc, 1)
    until(lambda: coordinator_completed(first["task_id"]))
    asked_coordinator = sum(map(is_coordinator_call, fake_openai.side_requests))

    fake_openai.reply(
        ToolCall(
            "SetBriefCategory",
            {"category": "answer", "reason": "Nothing changed since yesterday.", "quiet": True},
        )
    )
    fake_openai.reply("Changed since last time: nothing. Yesterday's brief stands.")
    clock.now = starts[1] - timedelta(minutes=59)
    quiet = wait_task_after(first["task_id"])

    assert wait_decided(quiet) == "drop"
    until(
        lambda: any(
            t["id"] == quiet and t["status"] == "completed" for t in rpc.call("task.list")["tasks"]
        )
    )
    assert [d["id"] for d in rpc.call("document.list")["documents"]] == [first["id"]]
    assert quiet not in {c["id"] for c in rpc.call("execution.list")["cards"]}
    assert sum(map(is_coordinator_call, fake_openai.side_requests)) == asked_coordinator


def test_a_brief_asked_for_in_chat_on_a_quiet_day_is_written_not_the_quiet_one_handed_back(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    starts = [catch_up(fake_google, day) for day in range(2)]
    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Catch-up: main is red; ask Sasha about the launch.")
    clock.now = starts[0] - timedelta(minutes=59)
    [first] = wait_documents(rpc, 1)
    fake_openai.reply(
        ToolCall(
            "SetBriefCategory",
            {"category": "answer", "reason": "Nothing changed since yesterday.", "quiet": True},
        )
    )
    fake_openai.reply("Changed since last time: nothing. Yesterday's brief stands.")
    clock.now = starts[1] - timedelta(minutes=59)
    quiet = wait_task_after(first["task_id"])
    assert wait_decided(quiet) == "drop"
    until(
        lambda: any(
            t["id"] == quiet and t["status"] == "completed" for t in rpc.call("task.list")["tasks"]
        )
    )

    fake_openai.reply(
        ToolCall("GenerateBrief", {"kind": "pre", "meeting_id": "catch-up-1"}, call_id="brief")
    )
    fake_openai.reply("Catch-up brief: Sasha, the launch, main's status.")
    fake_openai.reply("Here it is.")
    rpc.submit(rpc.call("session.create")["session_id"], "Brief me on today's catch-up")

    given = tool_output(fake_openai, "brief")
    assert given.get("task_id") != quiet, given
    assert "main's status" in given.get("body", ""), given


def wait_task_after(task_id: str) -> str:
    end = time.monotonic() + HANG_GUARD
    while time.monotonic() < end:
        if (newest := newest_pre_task()) != task_id:
            return newest
        time.sleep(0.05)
    raise AssertionError("No newer brief was started")


def acme_sync(fake_google: FakeGoogle, day: int) -> datetime:
    start = datetime(2026, 11, 10, 15, tzinfo=UTC) + timedelta(days=day)
    fake_google.calendar(USER).add(
        Event(
            f"acme-{day}",
            "Acme pilot sync",
            start,
            start + timedelta(hours=1),
            attendees=[(USER, "accepted"), ("priya@acme.com", "accepted")],
            organizer="priya@acme.com",
        )
    )
    return start


def test_a_first_meeting_with_someone_outside_is_briefed_the_day_before_and_a_repeat_an_hour_before(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    starts = [acme_sync(fake_google, day) for day in range(2)]
    passes = brief_passes(monkeypatch, "premeetings")

    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Acme pilot sync: Priya runs operations; ask for the CFO call.")
    clock.now = starts[0] - timedelta(hours=23, minutes=59)
    [first] = wait_documents(rpc, 1)
    assert first["title"] == "Acme pilot sync", "a new prospect's brief comes the day before"

    clock.now = starts[1] - timedelta(hours=23, minutes=59)
    passes.wait()
    assert len(pre_briefs()) == 1, "the meeting met before: its brief waits for the hour before"

    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Acme pilot sync: Priya sent the security review.")
    clock.now = starts[1] - timedelta(minutes=59)
    until(lambda: len(pre_briefs()) == 2)


def test_a_first_meetings_brief_cant_be_quiet_with_nothing_to_compare_it_with(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    start = catch_up(fake_google, 0)
    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply(
        ToolCall(
            "SetBriefCategory",
            {"category": "answer", "reason": "Nothing changed.", "quiet": True},
        )
    )
    fake_openai.reply("Catch-up: main is red; ask Sasha about the launch.")
    clock.now = start - timedelta(minutes=59)
    until(lambda: len(fake_openai.requests) >= 2)

    assert "no earlier brief" in str(conversation(fake_openai.requests[1]))
    assert decided(newest_pre_task()) != "drop"
    assert wait_decided(newest_pre_task()) == "show"


def test_a_brief_atlas_wrote_is_in_documents_before_the_coordinator_decides(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    start = catch_up(fake_google, 0)
    busy = Hold()
    fake_openai.reply(busy, ToolCall("ShowReport", {"report": 1}), when=is_coordinator_call)
    fake_openai.reply("Decided.", when=is_coordinator_call)
    fake_openai.reply("Catch-up: main is red; ask Sasha about the launch.")
    clock.now = start - timedelta(minutes=59)
    busy.wait_reached()

    [brief] = wait_documents(rpc, 1)
    assert brief["title"] == "Daily Catch-Up"
    assert decided(brief["task_id"]) is None
    busy.release()
    assert wait_decided(brief["task_id"]) == "show"


def test_a_brief_the_user_asks_for_is_not_set_against_the_last_one(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    starts = [catch_up(fake_google, day) for day in range(2)]
    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Catch-up: main is red; ask Sasha about the launch.")
    clock.now = starts[0] - timedelta(minutes=59)
    wait_documents(rpc, 1)

    clock.now = starts[0] + timedelta(hours=2)
    [tomorrow] = rpc.call(
        "calendar.list",
        {"start": starts[1].isoformat(), "end": (starts[1] + timedelta(hours=1)).isoformat()},
    )["meetings"]
    fake_openai.reply("Catch-up brief: Sasha, the launch, main's status.")
    asked = len(fake_openai.requests)
    rpc.call("brief.generate", {"kind": "pre", "meeting_id": tomorrow["id"]})
    until(lambda: len(fake_openai.requests) > asked)

    assert "main is red" not in str(conversation(fake_openai.requests[asked])), (
        "a brief the user asked for is the whole brief, never a line saying nothing changed"
    )


def test_quiet_left_empty_is_not_quiet_and_quiet_taken_back_reaches_the_user(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    rpc.call("brief.configure", {"morning": False})
    connect_google(rpc, browser, fake_google, USER)
    starts = [catch_up(fake_google, day) for day in range(2)]
    coordinator_decides(fake_openai, "ShowReport")
    fake_openai.reply("Catch-up: main is red; ask Sasha about the launch.")
    clock.now = starts[0] - timedelta(minutes=59)
    [first] = wait_documents(rpc, 1)

    fake_openai.reply(
        ToolCall(
            "SetBriefCategory",
            {"category": "answer", "reason": "Nothing changed.", "quiet": True},
        )
    )
    fake_openai.reply(
        ToolCall(
            "SetBriefCategory",
            {"category": "answer", "reason": "Sasha moved the launch.", "quiet": None},
        )
    )
    fake_openai.reply("Changed since last time: Sasha moved the launch to Friday.")
    coordinator_decides(fake_openai, "ShowReport")
    clock.now = starts[1] - timedelta(minutes=59)
    news = wait_task_after(first["task_id"])
    until(
        lambda: any(
            t["id"] == news and t["status"] == "completed" for t in rpc.call("task.list")["tasks"]
        )
    )

    assert wait_decided(news) == "show"
