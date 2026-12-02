"""The day's rounds do what the 8pm pass did: nothing runs at the end of the rep's day, an
Open item whose check was left with nothing to run it gets that check at the next round, and the
day's last round is told it closes the day, outside the hours the user lets Atlas write first
too."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas import config, paths
from atlas.store.db import connect
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.rpc import Rpc
from tests.api.test_open_item_identity import initial
from tests.api.test_rounds import ROUNDS, openings, quiet, wait_rounds, wait_until
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, conversation, prompt_sent


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    """A round goes over apps that can't tell Atlas of changes and standing checks; give it one,
    so these rounds have something to do."""
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")


CHECK = "This run follows up Open item"


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def at(hour: int, minute: int = 0, day: int = 9) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def tracked(fake_openai: FakeOpenAI, rpc: Rpc, session: str, name: str, clock: MovableClock):
    """An item the user asked Atlas to follow in a document's ask box, checked in three days."""
    item = perform(
        fake_openai,
        rpc,
        session,
        {
            **initial(name, ""),
            "text": f"Chase the PO for {name}.",
            "source_refs": [],
            "check_at": (clock() + timedelta(days=3)).timestamp(),
        },
    )["item"]
    into_an_ask_box(session)
    return item


def strand(item_id: str, at: float) -> None:
    """The item's Next check passed at `at` while nothing ran it, as when the engine was off."""
    with closing(connect()) as database, database:
        database.execute("UPDATE open_items SET check_at=? WHERE id=?", (at, item_id))


def is_check(body: dict[str, Any]) -> bool:
    return CHECK in str(conversation(body)[0]["content"])


def checked(fake: FakeOpenAI) -> list[str]:
    """Each check's first message, one per check, in the order they began."""
    return list(
        dict.fromkeys(str(conversation(b)[0]["content"]) for b in fake.requests if is_check(b))
    )


def test_nothing_runs_at_8pm(rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock) -> None:
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create")["session_id"]
    tracked(fake_openai, rpc, session, "evening-po", clock)
    before = len(fake_openai.requests)
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(20, 1)
    quiet()
    clock.now = at(21)
    quiet()

    assert len(fake_openai.requests) == before


def test_every_check_left_with_nothing_to_run_it_runs_without_waiting_for_a_round(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create")["session_id"]
    items = [tracked(fake_openai, rpc, session, f"po-{n}", clock)["id"] for n in range(25)]
    for _ in items:
        fake_openai.reply("Nothing has changed; stay quiet.", when=is_check)

    for item in items:
        strand(item, (clock() - timedelta(minutes=1)).timestamp())
    wait_until(lambda: len(checked(fake_openai)) == 25)
    quiet()

    checks = checked(fake_openai)
    assert len(checks) == 25 and all(any(item in check for check in checks) for item in items)
    assert all("Next check of Open item" in check and "came due" in check for check in checks)
    assert openings(fake_openai) == []
    pending = perform(fake_openai, rpc, session, {"action": "search"})
    # Each check that left no reason to look again leaves the item waiting for news.
    assert pending["total"] == 25 and all(item["check_at"] is None for item in pending["items"])


def test_a_full_queue_leaves_the_rest_of_the_slots_checks_and_its_round_for_later_passes(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create")["session_id"]
    items = [tracked(fake_openai, rpc, session, f"po-{n}", clock)["id"] for n in range(5)]
    with paths.config_file().open("a") as written:
        written.write("execution:\n  queued_tasks: 2\n")
    for _ in range(5):
        fake_openai.reply("Nothing has changed; stay quiet.", when=is_check)
    fake_openai.reply("Nothing needs the user.", when=lambda r: ROUNDS in prompt_sent(r))
    # Due at 8:59, so the checks and the 9:00 round come due together at the clock's move, and no
    # check is running as the clock moves past its lease.
    for item in items:
        strand(item, (at(9) - timedelta(minutes=1)).timestamp())

    clock.now = at(9)
    wait_until(lambda: len(checked(fake_openai)) == 5 and len(openings(fake_openai)) == 1)
    quiet()

    checks = checked(fake_openai)
    assert len(checks) == 5 and all(any(item in check for check in checks) for item in items)
    assert len(openings(fake_openai)) == 1


def test_the_days_last_round_is_told_it_closes_the_day(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    fake_openai.reply("Nothing needs the user.")
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(18)
    wait_rounds(fake_openai, 1)
    quiet()
    clock.now = at(19)
    first, last = wait_rounds(fake_openai, 2)

    assert "closes the day" not in first
    assert "closes the day" in last and "future check" in last


def from_ten_to_five() -> None:
    config.save_writing_first(
        config.WritingFirst.model_validate({"hours": {"start": "10:00", "end": "17:00"}})
    )


def test_outside_the_users_hours_an_overdue_check_still_starts(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # The user's hours hold only notices: the check still runs, and a card it brings waits.
    config.save_rep_timezone("UTC")
    from_ten_to_five()
    session = rpc.call("session.create")["session_id"]
    item = tracked(fake_openai, rpc, session, "early-po", clock)["id"]
    fake_openai.reply("Nothing has changed; stay quiet.", when=is_check)

    strand(item, (clock() - timedelta(minutes=1)).timestamp())
    wait_until(lambda: len(checked(fake_openai)) == 1)
    quiet()

    checks = checked(fake_openai)
    assert len(checks) == 1 and item in checks[0]


def test_the_days_last_round_closes_it_after_the_users_hours_end(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    from_ten_to_five()
    fake_openai.reply("Nothing needs the user.")
    fake_openai.reply("Nothing needs the user.")

    clock.now = at(18)
    wait_rounds(fake_openai, 1)
    quiet()
    clock.now = at(19)
    first, last = wait_rounds(fake_openai, 2)

    assert "closes the day" not in first
    assert "closes the day" in last
