"""Every Open item's Next check runs, however long ago it came due
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

from contextlib import closing
from datetime import timedelta

import pytest

from atlas import config
from atlas.store import next_checks, open_items
from atlas.store.db import connect
from atlas.store.observations import Observation
from tests.api.rpc import Rpc
from tests.api.test_rounds_close_the_day import CHECK, at, tracked
from tests.api.test_rounds_close_the_day import a_standing_check as a_standing_check
from tests.api.test_rounds_close_the_day import app_options as app_options
from tests.api.test_rounds_close_the_day import clock as clock
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until


def overdue(item_id: str, due: float) -> None:
    with closing(connect()) as database, database:
        database.execute("UPDATE open_items SET check_at=? WHERE id=?", (due, item_id))


def checked(fake: FakeOpenAI, items: list[str]) -> list[str]:
    found: list[str] = []
    for body in fake.requests:
        for item in items:
            if f"{CHECK} {item}" in str(body) and item not in found:
                found.append(item)
    return found


def test_an_item_whose_check_cant_start_never_holds_back_the_others(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    until(lambda: checked(fake_openai, [broken, good]) == [good])
