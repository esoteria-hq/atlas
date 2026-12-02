"""Closing an Open item stops the routines Atlas made for it, never the rep's own."""

import json
import time
from datetime import timedelta
from typing import Any

from tests.api.atlas_card_results import RESULT
from tests.api.open_item_steps import into_an_ask_box
from tests.api.open_item_writes import file_call
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Json, Rpc
from tests.api.test_automatic_routines import settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def trip(clock: MovableClock) -> dict[str, Any]:
    return {
        "action": "add",
        "goal_key": "austin-trip",
        "text": "The rep is in Austin Thursday to Sunday; the flight is Thursday at 7.",
        "done_when": "Over Sunday, when the rep is back.",
        "next": "Watch the flight for changes.",
        "waiting_on": "none",
        "check_at": clock().timestamp() + 86400,
        "evidence": "The rep said they're in Austin Thursday to Sunday.",
    }


def flight_follow_up(clock: MovableClock, **more: object) -> dict[str, Any]:
    """Atlas's checks of the flight (the `routine` tool's goal), from the user's chat or its own
    runs."""
    return {
        "name": "Austin flight checks",
        "prompt": "Check the Thursday flight to Austin for delays or gate changes.\n"
        "Finished when: The rep has landed in Austin.",
        "goal": "flight:austin-thursday",
        "at": (clock() + timedelta(days=1)).replace(tzinfo=None).isoformat(timespec="minutes"),
        "ends_at": (clock() + timedelta(days=3)).timestamp(),
        **more,
    }


def outputs(fake: FakeOpenAI) -> list[Json]:
    return [
        json.loads(part["output"])
        for part in fake.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]


def routine(rpc: Rpc, name: str) -> Json:
    return next(r for r in rpc.call("routine.list")["routines"] if r["name"] == name)


def routine_appears(rpc: Rpc, name: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while not any(r["name"] == name for r in rpc.call("routine.list")["routines"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return routine(rpc, name)


def settle_every_task(rpc: Rpc) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while any(t["status"] in {"ready", "running"} for t in rpc.call("task.list", {})["tasks"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)


def resolve(fake: FakeOpenAI, rpc: Rpc, session: str, item: Json, resolution: str) -> Json:
    fake.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "resolve",
                    "id": item["id"],
                    "expected_revision": item["revision"],
                    "resolution": resolution,
                    "evidence": "The rep said the trip is cancelled.",
                }
            ),
        )
    )
    fake.reply("I've closed the Austin trip.")
    rpc.submit(session, "The Austin trip is cancelled.")
    return outputs(fake)[-1]


def test_dropping_an_item_stops_atlas_routines_for_it_but_not_the_reps(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(trip(clock))))
    creates(fake_openai, flight_follow_up(clock))
    fake_openai.reply("I'll keep track of the trip and watch the flight.")
    rpc.submit(session, "I'm in Austin Thursday to Sunday, flight's at 7.")
    item = outputs(fake_openai)[0]["item"]
    rpc.call(
        "routine.save",
        {
            "name": "Austin weather",
            "instruction": "Tell me the Austin forecast for the trip.",
            "trigger": {"kind": "schedule", "cron": "0 8 * * *"},
        },
    )

    resolved = resolve(fake_openai, rpc, session, item, "dropped")

    assert resolved["item"]["status"] == "dropped"
    assert [stopped["name"] for stopped in resolved["stopped_routines"]] == ["Austin flight checks"]
    flights = routine(rpc, "Austin flight checks")
    assert flights["enabled"] is False and flights["next_at"] is None
    assert flights["automation"]["state"] == "stopped"
    weather = routine(rpc, "Austin weather")
    assert weather["enabled"] is True and weather["next_at"] is not None


def test_a_routine_named_for_an_item_in_a_later_turn_stops_when_it_is_fulfilled(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(trip(clock))))
    fake_openai.reply("I'll keep track of the trip.")
    rpc.submit(session, "I'm in Austin Thursday to Sunday, flight's at 7.")
    item = outputs(fake_openai)[0]["item"]
    creates(fake_openai, flight_follow_up(clock, open_item_id=item["id"]))
    fake_openai.reply("I'll watch the flight.")
    rpc.submit(session, "Keep an eye on that flight for me.")

    resolved = resolve(fake_openai, rpc, session, item, "fulfilled")

    assert [stopped["name"] for stopped in resolved["stopped_routines"]] == ["Austin flight checks"]
    assert routine(rpc, "Austin flight checks")["automation"]["state"] == "stopped"


def test_a_routine_left_untied_keeps_running_when_an_item_closes(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(trip(clock))))
    fake_openai.reply("I'll keep track of the trip.")
    rpc.submit(session, "I'm in Austin Thursday to Sunday, flight's at 7.")
    item = outputs(fake_openai)[0]["item"]
    creates(fake_openai, flight_follow_up(clock))
    fake_openai.reply("I'll watch the flight.")
    rpc.submit(session, "Keep an eye on that flight for me.")

    resolved = resolve(fake_openai, rpc, session, item, "dropped")

    assert resolved["stopped_routines"] == []
    assert routine(rpc, "Austin flight checks")["automation"]["state"] == "active"


def test_a_routine_cannot_be_tied_to_an_item_that_is_not_open(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    creates(fake_openai, flight_follow_up(clock, open_item_id="missing"))
    fake_openai.reply("I couldn't save the flight check.")
    rpc.submit(session, "Keep an eye on that flight for me.")

    assert "isn't open" in outputs(fake_openai)[-1]["error"]
    assert rpc.call("routine.list")["routines"] == []


def test_a_routine_scheduled_by_an_items_check_stops_with_that_item(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems", file_call({**trip(clock), "check_at": clock().timestamp() + 60})
        )
    )
    fake_openai.reply("I'll keep track of the trip.")
    rpc.submit(session, "I'm in Austin Thursday to Sunday, flight's at 7.")
    into_an_ask_box(session)
    item = outputs(fake_openai)[0]["item"]
    creates(fake_openai, flight_follow_up(clock))
    fake_openai.reply("Flight checks arranged.")
    clock.now += timedelta(seconds=61)
    assert routine_appears(rpc, "Austin flight checks")["automation"]["state"] == "active"
    settle_every_task(rpc)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The trip is still on.")
    rpc.submit(session, "How's the Austin trip looking?")
    item = outputs(fake_openai)[-1]["item"]

    resolved = resolve(fake_openai, rpc, session, item, "dropped")

    assert [stopped["name"] for stopped in resolved["stopped_routines"]] == ["Austin flight checks"]
    assert routine(rpc, "Austin flight checks")["automation"]["state"] == "stopped"


def test_a_routines_own_run_that_closes_its_item_finishes_and_ends_the_routine(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(trip(clock))))
    creates(fake_openai, flight_follow_up(clock))
    fake_openai.reply("I'll keep track of the trip and watch the flight.")
    rpc.submit(session, "I'm in Austin Thursday to Sunday, flight's at 7.")
    item = outputs(fake_openai)[0]["item"]
    flights = routine(rpc, "Austin flight checks")
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "resolve",
                    "id": item["id"],
                    "expected_revision": item["revision"],
                    "resolution": "not_applicable",
                    "evidence": "The airline cancelled the flight and the rep's trip with it.",
                }
            ),
        )
    )
    fake_openai.reply("The trip is off; nothing more to check.")

    ran = rpc.call("routine.run", {"routine_id": flights["id"]})["task_id"]

    assert settled(rpc, ran)["status"] == "completed"
    assert [stopped["name"] for stopped in outputs(fake_openai)[-1]["stopped_routines"]] == [
        "Austin flight checks"
    ]
    ended = routine(rpc, "Austin flight checks")
    assert ended["automation"]["state"] == "stopped" and ended["next_at"] is None


def test_a_routine_the_rep_changed_into_their_own_goal_outlives_the_item(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(trip(clock))))
    creates(fake_openai, flight_follow_up(clock))
    fake_openai.reply("I'll keep track of the trip and watch the flight.")
    rpc.submit(session, "I'm in Austin Thursday to Sunday, flight's at 7.")
    item = outputs(fake_openai)[0]["item"]
    flights = routine(rpc, "Austin flight checks")
    rpc.call(
        "routine.save",
        {
            "id": flights["id"],
            "name": "Austin flight checks",
            "instruction": "Check every flight I take to Austin for delays.",
            "trigger": {"kind": "once", "at": flights["next_at"]},
        },
    )

    resolved = resolve(fake_openai, rpc, session, item, "dropped")

    assert resolved["stopped_routines"] == []
    kept = routine(rpc, "Austin flight checks")
    assert kept["enabled"] is True and kept["automation"]["state"] == "active"


def test_a_card_of_a_routine_atlas_made_for_an_item_belongs_to_that_item(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(trip(clock))))
    fake_openai.reply("I'll keep track of the trip.")
    rpc.submit(session, "I'm in Austin Thursday to Sunday, flight's at 7.")
    item = outputs(fake_openai)[0]["item"]
    creates(fake_openai, flight_follow_up(clock, open_item_id=item["id"]))
    fake_openai.reply("I'll watch the flight.")
    rpc.submit(session, "Keep an eye on that flight for me.")
    flights = routine(rpc, "Austin flight checks")
    delayed = {**RESULT, "title": "Your Austin flight is delayed", "text": "It now leaves at 9."}
    fake_openai.reply(ToolCall("PublishResultCard", delayed))

    ran = rpc.call("routine.run", {"routine_id": flights["id"]})["task_id"]

    assert settled(rpc, ran)["status"] == "completed"
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The flight is delayed.")
    rpc.submit(session, "How's the Austin trip looking?")
    [card] = outputs(fake_openai)[-1]["live_cards"]
    assert card["id"] == ran and card["title"] == delayed["title"]
