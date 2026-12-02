"""A routine keeps the rep's time zone wherever they are, unless the rep named another place's
time; a one-off the model words as a local time becomes its moment in that zone
(docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md)."""

import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from atlas import config
from atlas.harness import routine_reading
from atlas.store import db
from tests.api.fake_mac import mac_on_the_line
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import routine_reading_reply
from tests.waits import HANG_GUARD

type Json = dict[str, Any]


def at(year: int, month: int, day: int, hour: int, minute: int = 0) -> float:
    return datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp()


def routine_once(rpc: Rpc, routine_id: str, until: Callable[[Json], bool]) -> Json:
    """The routine as listed once `until` holds of it, within a few of the engine's ticks."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        listed = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id)
        if until(listed) or time.monotonic() > deadline:
            return listed
        time.sleep(0.05)


def test_a_routine_keeps_the_reps_time_zone_as_it_becomes_known_and_as_they_travel(
    client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime(2026, 10, 12, 0, 0, tzinfo=UTC)
    saved = rpc.call(
        "routine.save",
        {
            "name": "Brief",
            "instruction": "Brief me",
            "trigger": {"kind": "schedule", "cron": "0 8 * * *"},
        },
    )["routine"]
    assert (saved["next_at"], saved["timezone"], saved["trigger"]["timezone"] is None) == (
        at(2026, 10, 12, 8),
        "UTC",
        True,
    )

    with mac_on_the_line(client, timezone="Asia/Calcutta") as mac:
        in_india = routine_once(rpc, saved["id"], lambda r: r["timezone"] != "UTC")
        mac.zoned("America/New_York")
        in_new_york = routine_once(rpc, saved["id"], lambda r: r["timezone"] != "Asia/Kolkata")

    assert (in_india["next_at"], in_india["timezone"]) == (at(2026, 10, 12, 2, 30), "Asia/Kolkata")
    elsewhere = db.connect()
    seen = elsewhere.execute("SELECT timezone FROM routines WHERE id=?", (saved["id"],)).fetchone()
    assert seen == ("America/New_York",)
    with db.transaction(elsewhere):
        elsewhere.execute("UPDATE routines SET name='Morning brief' WHERE id=?", (saved["id"],))
    elsewhere.close()
    assert (in_new_york["next_at"], in_new_york["timezone"]) == (
        at(2026, 10, 12, 12),
        "America/New_York",
    )


def test_a_routine_on_the_time_of_a_place_the_rep_named_stays_on_it_when_they_travel(
    client: TestClient, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime(2026, 10, 12, 0, 0, tzinfo=UTC)
    with mac_on_the_line(client, timezone="Asia/Kolkata") as mac:
        report = rpc.call(
            "routine.save",
            {
                "name": "Team report",
                "instruction": "Send the team report",
                "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "US/Eastern"},
            },
        )["routine"]
        brief = rpc.call(
            "routine.save",
            {
                "name": "Brief",
                "instruction": "Brief me",
                "trigger": {"kind": "schedule", "cron": "0 8 * * *"},
            },
        )["routine"]
        mac.zoned("Europe/London")
        routine_once(rpc, brief["id"], lambda r: r["timezone"] == "Europe/London")

    listed = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == report["id"])
    assert (listed["next_at"], listed["timezone"], listed["trigger"]["timezone"] is None) == (
        at(2026, 10, 12, 13),
        "America/New_York",
        False,
    )


def test_a_one_off_the_model_words_as_a_local_time_is_saved_for_that_time_where_the_rep_is(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime(2026, 10, 12, 0, 0, tzinfo=UTC)
    config.save_rep_timezone("Asia/Kolkata")
    call = {"name": "Call Acme", "prompt": "Remind me to call Acme", "at": "2026-10-13T09:00"}

    saved = save_in_chat(fake_openai, rpc, "create", call)

    assert (saved["next_at"], saved["trigger"]["timezone"]) == (at(2026, 10, 13, 3, 30), None)


def test_reading_a_routine_sentence_gives_the_model_the_reps_local_now_and_its_moment_back(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime(2026, 10, 12, 0, 0, tzinfo=UTC)
    config.save_rep_timezone("America/New_York")
    fake_openai.reply(
        routine_reading_reply(
            name="Call Acme",
            description="A reminder to call Acme",
            task="Remind me to call Acme",
            schedule_said="Tomorrow at 9 am",
            at="2026-10-12T09:00",
        ),
        when=lambda body: prompt_sent(body).startswith(routine_reading.INSTRUCTIONS),
    )

    read = rpc.call("routine.read", {"sentence": "Tomorrow at 9 remind me to call Acme"})

    asked = json.loads(conversation(fake_openai.side_requests[-1])[-1]["content"])
    assert (asked["now"], asked["timezone"]) == ("Sunday 2026-10-11T20:00", "America/New_York")
    assert (read["trigger"]["at"], read["trigger"]["timezone"]) == (at(2026, 10, 12, 13), None)


def save_in_chat(fake_openai: FakeOpenAI, rpc: Rpc, action: str, call: Json) -> Json:
    """The model creates or updates the routine `call` names in a new chat; the routine as
    saved."""
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": action, **call}))
    fake_openai.reply("Saved.")
    rpc.submit(session, "Set up the routine")
    return next(r for r in rpc.call("routine.list")["routines"] if r["name"] == call["name"])


def test_an_edit_that_leaves_the_zone_out_keeps_the_place_the_rep_named(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    clock.now = datetime(2026, 10, 12, 0, 0, tzinfo=UTC)
    config.save_rep_timezone("Asia/Kolkata")
    report = rpc.call(
        "routine.save",
        {
            "name": "Team report",
            "instruction": "Send the team report",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "America/New_York"},
        },
    )["routine"]

    edited = save_in_chat(
        fake_openai,
        rpc,
        "update",
        {
            "id": report["id"],
            "name": "Team report",
            "prompt": "Send the team report with the pipeline",
            "schedule": "0 9 * * 1",
        },
    )

    assert (edited["trigger"]["timezone"], edited["next_at"]) == (
        "America/New_York",
        at(2026, 10, 12, 13),
    )


def test_a_schedule_the_model_writes_is_in_the_users_own_time_and_follows_them(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    config.save_rep_timezone("Asia/Kolkata")

    saved = save_in_chat(
        fake_openai,
        rpc,
        "create",
        {"name": "Brief", "prompt": "Brief me", "schedule": "0 8 * * *"},
    )

    assert (saved["timezone"], saved["trigger"]["timezone"]) == ("Asia/Kolkata", None)


def test_updateroutine_takes_no_time_zone(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    call = {"name": "Call Acme", "prompt": "Call Acme", "at": "2026-10-13T09:00"}
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall("UpdateRoutine", {"action": "create", **call, "timezone": "America/New_York"})
    )
    fake_openai.reply("I couldn't save it.")

    rpc.submit(session, "Remind me to call Acme at 9 New York time")

    assert rpc.call("routine.list")["routines"] == []
