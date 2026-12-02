"""Every card Atlas brings on its own belongs to an open Open item of the rep's: a Wake-up's result
names one or is refused, an Open item check's card is its item's without naming it, and one item
carries one card (`test_one_card_per_item.py`; `test_rep_work_has_no_open_item.py`: the rep's own
work has none)."""

import time
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas.store import execution_cards, open_items
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT, settled
from tests.api.open_item_cards import an_open_item
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def live(item: str) -> list[str]:
    with closing(connect()) as database:
        # As stored: which item a card belongs to, whatever the clock says of its fade.
        return [card.task_id for card in execution_cards.shown_cards(database, item)]


def wake_up(rpc: Rpc, browser: TestClient, delivery: str, when: float) -> Json:
    """The Wake-up an issue change starts, once it finished."""
    known = {card["task"]["id"] for card in rpc.call("execution.list")["cards"]}
    assert post(browser, body(when=when), delivery=delivery).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = [
            card
            for card in rpc.call("execution.list")["cards"]
            if card["task"]["id"] not in known and card["task"]["status"] == "completed"
        ]
        if cards:
            return cards[0]
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_a_wake_up_result_naming_no_open_item_is_refused_then_belongs_to_the_one_it_names(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    card = wake_up(rpc, browser, "one", time.time())

    [refused] = refusals(fake_openai)
    assert "UpdateOpenItems" in refused and "open_item" in refused
    assert card["communication"] == RESULT["text"]
    assert live(item) == [card["task"]["id"]]


def test_a_closed_item_takes_a_card_only_from_the_work_that_closed_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    closed_before = an_open_item("handled-before", "Send the pilot plan.")
    item = an_open_item()
    with closing(connect()) as database:
        open_items.change(
            database,
            closed_before,
            1,
            {},
            evidence="The rep sent it.",
            task_id="",
            now=time.time(),
            resolution="fulfilled",
        )
    resolve = {
        "action": "resolve",
        "id": item,
        "expected_revision": 1,
        "resolution": "fulfilled",
        "evidence": "ENG-42 says the customer accepted the handoff.",
    }
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": closed_before}))
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(resolve)))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    card = wake_up(rpc, browser, "one", time.time())

    [refused] = refusals(fake_openai)
    assert "closed" in refused
    assert card["communication"] == RESULT["text"]
    assert live(item) == [card["task"]["id"]]


def _due_check(rpc: Rpc, item: str) -> dict[str, Any]:
    """The item's Next check, due now, run to its end: its card as it settled."""
    with closing(connect()) as database, database:
        before = {
            row[0]
            for row in database.execute(
                "SELECT task_id FROM execution_cards WHERE origin_kind='check' AND open_item_id=?",
                (item,),
            )
        }
        database.execute("UPDATE open_items SET check_at=? WHERE id=?", (time.time(), item))
    deadline = time.monotonic() + HANG_GUARD
    while True:
        with closing(connect()) as database:
            started = [
                row[0]
                for row in database.execute(
                    "SELECT task_id FROM execution_cards WHERE origin_kind='check' "
                    "AND open_item_id=?",
                    (item,),
                )
                if row[0] not in before
            ]
        if started:
            return settled(rpc, started[0])
        assert time.monotonic() < deadline, "the item's Next check never started"
        time.sleep(0.02)


def test_an_open_item_check_card_belongs_to_its_item_without_naming_it(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = rpc.call("session.create")["session_id"]
    tracked = {**TRACKED, "check_at": time.time() + 86400}
    item = perform(fake_openai, rpc, session, tracked)["item"]["id"]
    into_an_ask_box(session)
    other = an_open_item()
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": other}))
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))

    card = _due_check(rpc, item)

    [refused] = refusals(fake_openai)
    assert item in refused
    assert card["communication"] == RESULT["text"]
    assert live(item) == [card["task"]["id"]]
    assert live(other) == []


def test_a_second_check_card_on_an_item_that_has_one_is_refused(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = rpc.call("session.create")["session_id"]
    tracked = {**TRACKED, "check_at": time.time() + 86400}
    item = perform(fake_openai, rpc, session, tracked)["item"]["id"]
    into_an_ask_box(session)
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    first = _due_check(rpc, item)

    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "title": "Handoff still open"}))
    fake_openai.reply("Joined the first card instead.")
    _due_check(rpc, item)

    assert any("already has its card" in refused for refused in refusals(fake_openai))
    assert live(item) == [first["task"]["id"]]
