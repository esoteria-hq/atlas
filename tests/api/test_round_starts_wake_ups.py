"""The hourly Round starts the same Wake-up Jev's yes starts when it finds an Open item needing work
now: named for the item, saying why and what the Round read, on the chat's instructions, its card
straight to Needs you; it is refused, saying why, whatever would make that Wake-up wrong
(.scratch/round-starts-wake-ups/spec.md); and one for an item or record other work is running on
starts after that work (docs/adr/2026-11-15-one-run-per-open-item.md)."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas import config, paths
from atlas.store import open_items, runs
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import an_open_item
from tests.api.open_item_steps import perform
from tests.api.proactive_cases_rounds import rounds_ended
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD, quiet_for


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    """A round goes over apps that can't tell Atlas of changes and standing checks; give it one,
    so these rounds have something to do."""
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def is_round(body: dict[str, Any]) -> bool:
    return "# Doing rounds" in prompt_sent(body)


def is_wake_up(body: dict[str, Any]) -> bool:
    return "## Looking into a change" in prompt_sent(body) and not is_round(body)


def for_item(item: str) -> Callable[[dict[str, Any]], bool]:
    """A Wake-up's request about the Open item `item`, never its Next check's."""

    def about(body: dict[str, Any]) -> bool:
        opening = first_message(body)
        return is_wake_up(body) and item in opening and "This run follows up" not in opening

    return about


def wait_until(holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def outputs(fake: FakeOpenAI) -> list[Any]:
    """What each of the last round request's tool calls answered, in order."""
    last = [body for body in fake.requests if is_round(body)][-1]
    return [
        json.loads(part["output"])
        for part in last["input"]
        if part.get("type") == "function_call_output"
    ]


def wake_ups() -> list[runs.Run]:
    with closing(connect()) as database:
        return runs.recent(database, trigger="event", limit=20)


def first_message(body: dict[str, Any]) -> str:
    return str(conversation(body)[0]["content"])


def start(item: str, why: str, *sources: dict[str, str]) -> ToolCall:
    return ToolCall("StartWakeUp", {"open_item": item, "why": why, "sources": list(sources)})


HUBSPOT_DEAL = {"connection_id": "hubspot-1", "product": "deals", "record": "deal-981"}


def test_a_round_starts_a_wake_up_for_an_open_item_whose_card_reaches_needs_you(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    why = "Acme's deal moved to Contract sent in HubSpot an hour ago."
    fake_openai.reply(start(item, why, HUBSPOT_DEAL), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    card = {**RESULT, "title": "Acme's contract is out for signature"}
    fake_openai.reply(ToolCall("PublishResultCard", card), when=is_wake_up)

    clock.now = at(9)

    wait_until(
        lambda: any(c["title"] == card["title"] for c in rpc.call("execution.list")["cards"])
    )
    [shown] = rpc.call("execution.list")["cards"]
    assert shown["open_item_id"] == item
    [started] = outputs(fake_openai)[:1]
    assert started["started"] is True
    [run] = wake_ups()
    assert (run.toolset, run.surface) == ("wake_up", "wake")
    wake = next(body for body in fake_openai.requests if is_wake_up(body))
    opening = first_message(wake)
    assert "Not a message from the user" in opening.split("\n")[0]
    for said in [item, why, "hubspot-1", "deal-981"]:
        assert said in opening
    assert "guessed" not in opening
    assert not any(is_coordinator_call(each) for each in fake_openai.side_requests)


def no_longer_tracked(item: str, monitoring: str) -> None:
    """The user paused or stopped tracking the item."""
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {"monitoring": monitoring, "inactive_reason": f"The user {monitoring} it."},
            evidence=f"The user {monitoring} it.",
            task_id="",
            now=time.time(),
        )


def closed(item: str) -> None:
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {},
            evidence="Acme signed.",
            task_id="",
            now=time.time(),
            resolution="fulfilled",
        )


def test_a_round_is_refused_a_second_start_and_a_closed_paused_or_stopped_item(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    acme = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    globex = an_open_item("globex-renewal", "Globex's renewal is due.")
    paused = an_open_item("initech-pilot", "Initech's pilot ends soon.")
    stopped = an_open_item("hooli-trial", "Hooli's trial needs a decision.")
    closed(globex)
    no_longer_tracked(paused, "paused")
    no_longer_tracked(stopped, "stopped")
    why = "Something moved."
    fake_openai.reply(start(acme, why), when=is_round)
    fake_openai.reply(start(acme, why), when=is_round)
    fake_openai.reply(start(globex, why), when=is_round)
    fake_openai.reply(start(paused, why), when=is_round)
    fake_openai.reply(start(stopped, why), when=is_round)
    fake_openai.reply(start("no-such-item", why), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply("Nothing needs the user.", when=is_wake_up)

    clock.now = at(9)

    wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 7)
    first, again, was_closed, was_paused, was_stopped, unknown = outputs(fake_openai)
    assert first["started"] is True
    assert "already started a Wake-up for it" in again["error"]
    assert "closed" in was_closed["error"]
    assert "paused" in was_paused["error"]
    assert "stopped" in was_stopped["error"]
    assert "no-such-item" in unknown["error"]
    wait_until(lambda: len(wake_ups()) == 1)


def test_a_rounds_start_for_an_item_whose_wake_up_is_running_waits_for_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    acme = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    why = "Acme's deal moved."
    working = Hold()
    fake_openai.reply(start(acme, why), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply(working, "Acme's contract is checked.", when=is_wake_up)
    fake_openai.reply(start(acme, why), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Acme's is in hand."}), when=is_round)
    fake_openai.reply("Acme's contract was checked an hour ago.", when=is_wake_up)

    clock.now = at(9)
    working.wait_reached()
    try:
        clock.now = at(10)
        wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 4)
        [held] = outputs(fake_openai)[:1]
        assert held["started"] is True and "starts once it ends" in held["waits"]
        assert quiet_for(0.75, lambda: len([b for b in fake_openai.requests if is_wake_up(b)]) > 1)
    finally:
        working.release()
    wait_until(lambda: len([body for body in fake_openai.requests if is_wake_up(body)]) >= 2)
    assert len(wake_ups()) == 2


def test_a_round_is_refused_with_proactivity_off_or_a_full_queue(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    acme = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    reading, again = Hold(), Hold()
    fake_openai.reply(reading, start(acme, "Acme's deal moved."), when=is_round)
    fake_openai.reply(again, start(acme, "Acme's deal moved."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Nothing started."}), when=is_round)

    clock.now = at(9)
    reading.wait_reached()
    settings = paths.config_file().read_text() if paths.config_file().exists() else ""
    paths.config_file().write_text(settings + "proactivity:\n  enabled: false\n")
    reading.release()
    again.wait_reached()
    paths.config_file().write_text(settings + "execution:\n  queued_tasks: 1\n")
    again.release()
    wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 3)

    off, full = outputs(fake_openai)
    assert "proactivity is off" in off["error"]
    assert "queue is full" in full["error"]
    time.sleep(0.7)
    assert wake_ups() == []


def test_a_wake_up_the_round_starts_waits_while_another_works_its_thread(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    acme = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    pilot = an_open_item("acme-pilot", "Acme's pilot needs a sign-off.")
    working = Hold()
    fake_openai.reply(start(acme, "The deal moved.", HUBSPOT_DEAL), when=is_round)
    fake_openai.reply(start(pilot, "The same deal names the pilot.", HUBSPOT_DEAL), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started two."}), when=is_round)
    fake_openai.reply(working, "The contract is checked.", when=for_item(acme))
    fake_openai.reply("The pilot is checked.", when=for_item(pilot))

    clock.now = at(9)

    working.wait_reached()
    try:
        wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 3)
        started, held = outputs(fake_openai)[:2]
        # Started a moment after Acme's, which may not have been picked up yet to say so.
        assert started["started"] is True and held["started"] is True
        assert quiet_for(0.75, lambda: any(for_item(pilot)(body) for body in fake_openai.requests))
    finally:
        working.release()

    wait_until(lambda: any(for_item(pilot)(body) for body in fake_openai.requests))
    assert len(wake_ups()) == 2


def test_a_round_is_refused_while_the_items_wake_up_waits_on_the_users_answer(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    acme = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    why = "Acme's deal moved to Contract sent."
    asked = {
        "questions": [{"question": "Send Acme the contract today?", "options": ["Yes", "No"]}],
        "open_item": acme,
    }
    fake_openai.reply(start(acme, why), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply(ToolCall("AskUserQuestion", asked), when=is_wake_up)

    clock.now = at(9)
    wait_until(lambda: any(c["needs_you"] for c in rpc.call("execution.list")["cards"]))
    fake_openai.reply(start(acme, why), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Acme's waits."}), when=is_round)
    clock.now = at(10)

    wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 4)
    [refused] = outputs(fake_openai)[:1]
    assert "already being worked on" in refused["error"]
    time.sleep(0.5)
    assert len(wake_ups()) == 1


def is_check(body: dict[str, Any]) -> bool:
    return "This run follows up Open item" in str(body["input"]) and not is_round(body)


def test_a_rounds_start_for_an_item_whose_check_is_running_waits_for_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create")["session_id"]
    added = {
        "action": "add",
        "goal_key": "acme-po",
        "text": "Pricing sent to Acme; their PO is owed.",
        "done_when": "Acme's PO has arrived.",
        "next": "Chase the PO.",
        "waiting_on": "them",
        "check_at": at(9, 30).timestamp(),
        "evidence": "The user asked to track Acme's PO.",
    }
    acme = str(perform(fake_openai, rpc, session, added)["item"]["id"])
    checking = Hold()
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Nothing new."}), when=is_round)
    fake_openai.reply(checking, "Acme's PO is chased.", when=is_check)
    fake_openai.reply(start(acme, "Acme's PO is late."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Acme's is in hand."}), when=is_round)
    fake_openai.reply("The PO was chased minutes ago.", when=for_item(acme))

    clock.now = at(9)
    # The 9:00 round ends before the clock moves: a move past a running round's lease (60 s)
    # gives it back to run again, and its run again would take the 10:00 round's replies.
    wait_until(lambda: any(is_round(body) for body in fake_openai.requests) and rounds_ended())
    clock.now = at(9, 30)
    checking.wait_reached()
    try:
        clock.now = at(10)
        wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 3)
        [held] = outputs(fake_openai)[:1]
        assert held["started"] is True and "starts once it ends" in held["waits"]
        assert quiet_for(0.75, lambda: any(for_item(acme)(b) for b in fake_openai.requests))
    finally:
        checking.release()
    wait_until(lambda: any(for_item(acme)(body) for body in fake_openai.requests))


def test_a_round_whose_run_lost_its_lease_runs_again_and_ends_once(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """The engine stalled past the round's 60-second lease: its task is given back and taken up
    again, so the same round leaves its note, never stopped as if the user had stopped it."""
    config.save_rep_timezone("UTC")
    stall = Hold()
    fake_openai.reply(stall, ToolCall("SearchPastChats", {"query": "charges"}), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "No charge over $100."}), when=is_round)

    clock.now = at(9)
    stall.wait_reached()
    clock.now = at(9, 2)
    stall.release()

    def ended() -> list[tuple[str, str]]:
        with closing(connect()) as database:
            return database.execute(
                "SELECT t.status,r.note FROM rounds r JOIN tasks t ON t.id=r.task_id "
                "WHERE t.status NOT IN ('ready','running')"
            ).fetchall()

    wait_until(lambda: bool(ended()))
    assert ended() == [("completed", "No charge over $100.")]
