"""An Open item's check time is a time its block says, to the minute: one that is no time is
refused with nothing changed, a valid one moves the check, and a paused item's never fires.
The item's Next check is the one record of it: no routine stands beside it
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

import json
import re
import time
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.store import open_items
from atlas.store.db import connect
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.open_item_writes import block, raw_write, to_the_minute
from tests.api.rpc import Rpc
from tests.api.test_open_item_search import pending
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.waits import quiet_for


def _written(fake_openai: FakeOpenAI, rpc: Rpc, session: str, text: str) -> dict[str, Any]:
    """One chat turn that writes `text` as an item's block: what the call gave the model."""
    fake_openai.reply(ToolCall("UpdateOpenItems", raw_write(text, "Track the quote.")))
    fake_openai.reply("Tracked.")
    rpc.submit(session, "Track this.")
    return next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )


def _with_check(text: str, check: str) -> str:
    return re.sub(r"- Next check: .*", f"- Next check: {check}", text)


@pytest.mark.parametrize("check", ["2026-13-40 25:00 (look again)", "1792384200000 (look again)"])
def test_a_check_time_that_is_no_time_creates_neither_item_nor_check(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
    check: str,
) -> None:
    session = rpc.call("session.create")["session_id"]
    result = _written(fake_openai, rpc, session, _with_check(block(pending(clock)), check))
    assert "Next check is a time (%Y-%m-%d %H:%M)" in result["error"]
    with connect() as database:
        for table in ("open_items", "open_item_history", "open_item_checks", "routines"):
            assert database.execute("SELECT count(*) FROM " + table).fetchone()[0] == 0


def _checks(fake_openai: FakeOpenAI) -> list[str]:
    return [
        str(conversation(body)[0]["content"])
        for body in fake_openai.requests
        if CHECK in str(conversation(body)[0]["content"])
    ]


CHECK = "This run follows up Open item"


def test_a_bad_check_time_leaves_the_item_and_its_history_as_they_were(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = perform(fake_openai, rpc, session, pending(clock))["item"]
    with connect() as database:
        current = open_items.get(database, item["id"])
    assert current is not None
    result = _written(
        fake_openai, rpc, session, _with_check(block({}, current), "2026-13-40 25:00 (look again)")
    )
    assert "Next check is a time" in result["error"]
    state = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})
    assert state["item"] == item and len(state["history"]) == 1
    tomorrow = to_the_minute(clock().timestamp() + 2 * 86400)
    changed = perform(
        fake_openai,
        rpc,
        session,
        {"action": "edit", "id": item["id"], "check_at": tomorrow, "evidence": "Look tomorrow."},
    )["item"]
    assert changed["id"] == item["id"] and changed["revision"] == 2
    assert changed["check_at"] == tomorrow


def test_a_paused_items_check_never_fires_and_a_bad_time_is_still_refused(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    session = rpc.call("session.create")["session_id"]
    paused = {**pending(clock), "monitoring": "paused", "inactive_reason": "The user paused this."}
    refused = _written(
        fake_openai, rpc, session, _with_check(block(paused), "2026-13-40 25:00 (look again)")
    )
    assert "Next check is a time" in refused["error"]
    item = perform(fake_openai, rpc, session, paused)["item"]
    into_an_ask_box(session)
    assert item["monitoring"] == "paused"
    fake_openai.reply("Looked.", when=lambda body: CHECK in str(conversation(body)[0]["content"]))
    clock.now = datetime.fromtimestamp(clock().timestamp() + 2 * 86400, UTC)
    assert quiet_for(0.75, lambda: bool(_checks(fake_openai)))


def test_a_check_resumed_with_no_time_runs_once_the_user_gives_it_one(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    session = rpc.call("session.create")["session_id"]
    item = perform(fake_openai, rpc, session, pending(clock))["item"]
    into_an_ask_box(session)

    def edit(**fields: Any) -> None:
        changed = {"action": "edit", "id": item["id"], "evidence": "The user said so.", **fields}
        assert "item" in perform(fake_openai, rpc, session, changed)

    edit(monitoring="paused", inactive_reason="The user paused this.")
    # Resumed while waiting for news: no Next check yet.
    edit(monitoring="active", check_at=None)
    tomorrow = to_the_minute(clock().timestamp() + 86400)
    edit(check_at=tomorrow)
    fake_openai.reply("Looked.", when=lambda body: CHECK in str(conversation(body)[0]["content"]))

    clock.now = datetime.fromtimestamp(tomorrow + 60, UTC)
    # Its check goes when due, never held as if the item were still paused.
    _wait(lambda: any(item["id"] in check for check in _checks(fake_openai)))


def test_far_future_calendar_seconds_have_no_arbitrary_day_horizon(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    session = rpc.call("session.create")["session_id"]
    seconds = datetime(9999, 1, 1, tzinfo=UTC).timestamp()
    item = perform(fake_openai, rpc, session, {**pending(clock), "check_at": seconds})["item"]
    assert item["check_at"] == seconds
    with connect() as database:
        found = open_items.get(database, item["id"])
    assert found is not None and found.check_at == seconds


def test_an_items_check_is_named_for_the_item_it_follows(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    added = {**pending(clock), "check_at": clock().timestamp() + 3600}
    item = perform(fake_openai, rpc, session, added)["item"]
    into_an_ask_box(session)
    fake_openai.reply("Looked.", when=lambda body: CHECK in str(conversation(body)[0]["content"]))

    clock.now = datetime.fromtimestamp(clock().timestamp() + 3660, UTC)
    _wait(lambda: bool(_checks(fake_openai)))

    with connect() as database:
        (name,) = database.execute(
            "SELECT title FROM execution_cards WHERE origin_kind='check' AND open_item_id=?",
            (item["id"],),
        ).fetchone()
    assert name == item["text"].rstrip(".")


def _wait(holds: Any) -> None:
    from tests.waits import HANG_GUARD

    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)
