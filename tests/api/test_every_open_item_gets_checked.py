"""Every Open item's Next check runs, however long ago it came due: an item whose Next check
passed while nothing ran it (live 2026-11-11, rowanvholland10: four items 39 hours overdue) is
checked at the next pass, with no round needed, and a burst of them starts a few at a time
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

from contextlib import closing
from datetime import timedelta

import pytest

from atlas import config
from atlas.store import next_checks, open_items
from atlas.store.db import connect
from atlas.store.observations import Observation
from tests.api.rpc import Rpc
from tests.api.test_rounds import quiet, wait_until
from tests.api.test_rounds_close_the_day import CHECK, at, tracked
from tests.api.test_rounds_close_the_day import a_standing_check as a_standing_check
from tests.api.test_rounds_close_the_day import app_options as app_options
from tests.api.test_rounds_close_the_day import clock as clock
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold


def overdue(item_id: str, due: float) -> None:
    """The item's Next check passed at `due` while nothing ran it."""
    with closing(connect()) as database, database:
        database.execute("UPDATE open_items SET check_at=? WHERE id=?", (due, item_id))


def test_an_item_whose_next_check_passed_long_ago_is_checked_at_the_next_pass(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create")["session_id"]
    item = tracked(fake_openai, rpc, session, "po-unchecked", clock)["id"]
    fake_openai.reply("Nothing has changed; stay quiet.", when=lambda r: CHECK in str(r))

    overdue(item, (clock() - timedelta(hours=39)).timestamp())
    wait_until(lambda: checked(fake_openai, [item]) == [item])
    quiet()

    checks = [str(body["input"]) for body in fake_openai.requests if CHECK in str(body)]
    assert len(checks) == 1 and item in checks[0]


def test_overdue_checks_start_a_few_at_a_time_and_the_users_chat_never_waits_behind_them(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """First discovery's items share a default deadline, so many come due together (at a deploy,
    after a new connection): their checks start a few at a time, the most overdue first, and the
    user's message is answered meanwhile, never "Task queued"."""
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create")["session_id"]
    items = [tracked(fake_openai, rpc, session, f"po-{n}", clock)["id"] for n in range(10)]
    checking = Hold()
    for _ in items:
        fake_openai.reply(
            checking, "Nothing has changed; stay quiet.", when=lambda r: CHECK in str(r)
        )

    for n, item in enumerate(items):
        overdue(item, (clock() - timedelta(hours=39 - n)).timestamp())
    checking.wait_reached()
    quiet()
    first = checked(fake_openai, items)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Acme signed on Tuesday.", when=lambda r: "Where is Acme" in str(r))
    said = rpc.submit(chat, "Where is Acme at?")[-1]["payload"]["text"]
    checking.release()
    wait_until(lambda: len(checked(fake_openai, items)) == len(items))

    assert said == "Acme signed on Tuesday."
    assert first == items[:2]
    assert sorted(checked(fake_openai, items)) == sorted(items)


def checked(fake: FakeOpenAI, items: list[str]) -> list[str]:
    """The items whose checks called the model, in the order they first did."""
    found: list[str] = []
    for body in fake.requests:
        for item in items:
            if f"{CHECK} {item}" in str(body) and item not in found:
                found.append(item)
    return found


def test_an_item_whose_check_cant_start_never_holds_back_the_others(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One item whose Wake-up can't be written, for whatever reason, is logged and left; the item
    beside it, due later, is still checked."""
    config.save_rep_timezone("UTC")
    session = rpc.call("session.create")["session_id"]
    broken = tracked(fake_openai, rpc, session, "po-broken", clock)["id"]
    good = tracked(fake_openai, rpc, session, "po-good", clock)["id"]
    writing = next_checks.observation

    def failing(item: open_items.Item, now: float) -> Observation:
        if item.id == broken:
            raise RuntimeError("a row this engine can't read")
        return writing(item, now)

    monkeypatch.setattr(next_checks, "observation", failing)
    fake_openai.reply("Nothing has changed; stay quiet.", when=lambda r: CHECK in str(r))

    overdue(broken, (clock() - timedelta(hours=39)).timestamp())
    overdue(good, (clock() - timedelta(hours=38)).timestamp())
    clock.now = at(9)
    wait_until(lambda: checked(fake_openai, [broken, good]) == [good])
