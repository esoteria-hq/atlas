"""The Wake-ups a round starts show up for the next round and for the user: the next round's first
message lists them, each with its Open item, the round's reason and how it ended; the round's
note names them; and What Atlas did shows a Round's Wake-up as started by the hourly round, with
its reason (.scratch/round-starts-wake-ups/spec.md, "Where a Round's Wake-up comes from")."""

from contextlib import closing
from typing import Any

import pytest

from atlas import config, paths
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_round_starts_wake_ups import (
    HUBSPOT_DEAL,
    at,
    closed,
    for_item,
    is_round,
    start,
    wait_until,
    wake_ups,
)
from tests.api.test_rounds import wait_rounds
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import quiet_for, until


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


def wake_up_tasks() -> list[str]:
    """Each Wake-up's task status, oldest first."""
    with closing(connect()) as database:
        return [
            str(row[0])
            for row in database.execute(
                "SELECT status FROM tasks WHERE parent_id IS NULL AND trigger='event' "
                "ORDER BY created_at,id"
            )
        ]


def rounds_ended() -> bool:
    """Whether every round so far has ended. The test moves the clock on an hour only after this:
    a round still at work would find its lease an hour stale and its note refused."""
    with closing(connect()) as database:
        return all(
            row[0] == "completed"
            for row in database.execute(
                "SELECT t.status FROM rounds r JOIN tasks t ON t.id=r.task_id"
            )
        )


def part(opening: str, heading: str) -> str:
    """The paragraph of a round's first message that opens with `heading`."""
    return next(each for each in opening.split("\n\n") if each.startswith(heading))


def line_with(text: str, words: str) -> str:
    return next(line for line in text.splitlines() if words in line)


def test_the_next_round_opens_with_the_wake_ups_the_last_one_started_and_how_each_ended(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    acme = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    globex = an_open_item("globex-renewal", "Globex's renewal is due.")
    initech = an_open_item("initech-pilot", "Initech's pilot ends soon.")
    acme_why = "Acme's deal moved to Contract sent in HubSpot."
    globex_why = "Globex's renewal date moved up a week."
    initech_why = "Initech's pilot report landed."
    fake_openai.reply(start(acme, acme_why, HUBSPOT_DEAL), when=is_round)
    fake_openai.reply(start(globex, globex_why), when=is_round)
    fake_openai.reply(start(initech, initech_why), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Went over HubSpot."}), when=is_round)
    fake_openai.reply(
        ToolCall("PublishResultCard", {**RESULT, "title": "Acme's contract is out"}),
        when=for_item(acme),
    )
    fake_openai.reply("Globex's renewal is already in hand.", when=for_item(globex))
    working = Hold()
    fake_openai.reply(working, "Initech's report is read.", when=for_item(initech))

    clock.now = at(9)
    working.wait_reached()
    try:
        wait_until(lambda: sorted(wake_up_tasks()) == ["completed", "completed", "running"])
        until(rounds_ended)
        fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Nothing new."}), when=is_round)
        clock.now = at(10)
        opening = wait_rounds(fake_openai, 2)[1]
    finally:
        working.release()

    last_round = line_with(opening, "The last round ran at")
    assert "Went over HubSpot." in last_round
    for item in (acme, globex, initech):
        assert item in last_round
    started = part(opening, "Wake-ups the rounds started")
    assert acme_why in line_with(started, acme)
    assert "done, with a card for the user" in line_with(started, acme)
    assert globex_why in line_with(started, globex)
    assert "done quietly, no card" in line_with(started, globex)
    assert "Globex's renewal is already in hand." in line_with(started, globex)
    assert initech_why in line_with(started, initech)
    assert "still running" in line_with(started, initech)
    # Each is listed once, here, not again among the other Wake-ups and checks.
    assert acme_why not in opening.replace(started, "")


def test_a_round_hears_how_a_wake_up_an_earlier_round_saw_still_running_ended(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    initech = an_open_item("initech-pilot", "Initech's pilot ends soon.")
    why = "Initech's pilot report landed."
    working = Hold()
    fake_openai.reply(start(initech, why), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Initech's."}), when=is_round)
    fake_openai.reply(working, "Initech's report is read.", when=for_item(initech))

    clock.now = at(9)
    working.wait_reached()
    try:
        until(rounds_ended)
        fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Initech's runs."}), when=is_round)
        clock.now = at(10)
        still = wait_rounds(fake_openai, 2)[1]
        until(rounds_ended)
        clock.now = at(10, 30)
    finally:
        working.release()
    wait_until(lambda: wake_up_tasks() == ["completed"])
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Nothing new."}), when=is_round)
    clock.now = at(11)
    opening = wait_rounds(fake_openai, 3)[2]

    assert "still running" in line_with(part(still, "Wake-ups the rounds started"), initech)
    ended = line_with(part(opening, "Wake-ups the rounds started"), initech)
    assert why in ended
    assert "done quietly, no card" in ended
    assert "Initech's report is read." in ended
    assert "ended Friday, October 09, 2026, 10:30" in ended
    # Listed once, in the round's own list, not again among the other Wake-ups and checks.
    assert why not in opening.replace(part(opening, "Wake-ups the rounds started"), "")


def test_what_atlas_did_shows_a_rounds_wake_up_as_started_by_the_hourly_round_with_its_reason(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    acme = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    why = "Acme's deal moved to Contract sent in HubSpot."
    fake_openai.reply(start(acme, why, HUBSPOT_DEAL), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply(
        ToolCall("PublishResultCard", {**RESULT, "title": "Acme's contract is out"}),
        when=for_item(acme),
    )

    clock.now = at(9)
    wait_until(lambda: wake_up_tasks() == ["completed"])

    [run] = wake_ups()
    records = {each["id"]: each for each in rpc.call("trail.list", {})["records"]}
    result = records[f"result:{run.task_id}"]
    assert (result["text"], result["origin"]) == ("Acme's contract is out", "atlas:round")
    assert result["by"] == {"kind": "round", "name": why}


def two_starts_on_one_record(fake_openai: FakeOpenAI) -> tuple[str, Hold]:
    """A round starts Acme's and its pilot's Wake-ups on one HubSpot deal, Acme's still at work:
    the pilot's item, and the hold on Acme's run."""
    acme = an_open_item("acme-contract", "Acme's deal waits on its contract.")
    pilot = an_open_item("acme-pilot", "Acme's pilot needs a sign-off.")
    working = Hold()
    fake_openai.reply(start(acme, "The deal moved.", HUBSPOT_DEAL), when=is_round)
    fake_openai.reply(start(pilot, "The same deal names the pilot.", HUBSPOT_DEAL), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started two."}), when=is_round)
    fake_openai.reply(working, "The contract is checked.", when=for_item(acme))
    fake_openai.reply("The pilot is checked.", when=for_item(pilot))
    return pilot, working


def test_a_held_wake_up_whose_item_closed_meanwhile_never_runs_and_the_next_round_hears_why(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    pilot, working = two_starts_on_one_record(fake_openai)

    clock.now = at(9)
    working.wait_reached()
    try:
        wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 3)
        closed(pilot)
    finally:
        working.release()
    wait_until(lambda: sorted(wake_up_tasks()) == ["completed", "stopped"])
    until(rounds_ended)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Nothing new."}), when=is_round)
    clock.now = at(10)
    opening = wait_rounds(fake_openai, 2)[1]

    assert not any(for_item(pilot)(body) for body in fake_openai.requests)
    line = line_with(part(opening, "Wake-ups the rounds started"), pilot)
    assert "stopped" in line and "its Open item was closed" in line


def test_a_held_wake_up_waits_through_proactivity_off_and_starts_once_it_is_on(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    pilot, working = two_starts_on_one_record(fake_openai)
    settings = paths.config_file().read_text() if paths.config_file().exists() else ""

    clock.now = at(9)
    working.wait_reached()
    try:
        wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 3)
        paths.config_file().write_text(settings + "proactivity:\n  enabled: false\n")
    finally:
        working.release()
    wait_until(lambda: sorted(wake_up_tasks()) == ["completed", "ready"])
    assert quiet_for(0.75, lambda: any(for_item(pilot)(body) for body in fake_openai.requests))
    paths.config_file().write_text(settings)

    wait_until(lambda: any(for_item(pilot)(body) for body in fake_openai.requests))
