"""Atlas withdraws a live card whose ask no longer applies."""

import json
import time
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient

from atlas import paths
from atlas.store import stuck_cards
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.card_drafts import a_card_with_a_draft
from tests.api.loop_passes import engine_acted
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.api.test_cards_belong_to_open_items import wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD

WHY = "The user confirmed Friday on the issue themselves."


def until(check: Any) -> Any:
    deadline = time.monotonic() + HANG_GUARD
    while not (found := check()):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return found


def test_withdrawing_a_card_stops_its_waiting_work_and_its_pending_review(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    item = an_open_item("linear:pilot-handoff", "Confirm Friday for the pilot.")
    prepared = {**RESULT, "intent": "prepared_action", "open_item": item}
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply(ToolCall("PublishResultCard", prepared))
    assert post(browser, body(when=time.time())).status_code == 200
    card, draft = reviewing(rpc)
    withdrawing = {"action": "withdraw_card", "id": item, "card": card["id"], "reason": WHY}
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing))
    fake_openai.reply("Withdrawn.")
    before = len(fake_openai.requests)

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200

    until(lambda: rpc.call("execution.list")["cards"] == [])
    assert until(lambda: rpc.call("approval.list")["cards"] == [])
    withdrawn = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert withdrawn["task"]["status"] == "stopped"
    assert withdrawn["disposition"] == {"kind": "dismissed", "withdrawn_reason": WHY}
    [review] = withdrawn["reviews"]
    assert review["id"] == draft["id"] and review["status"] == "dismissed"
    engine_acted(fake_openai)
    assert len(fake_openai.requests) == before + 2


def test_a_card_is_withdrawn_by_the_id_open_items_md_shows_for_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item("linear:pilot-handoff", "Confirm Friday for the pilot.")
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))
    card = wake_up(rpc, browser, "one", time.time())
    block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
    shown = next(
        line.removeprefix("- Live card: ").split(" ", 1)[0]
        for line in block.splitlines()
        if line.startswith("- Live card: ")
    )
    withdrawing = {"action": "withdraw_card", "id": item, "card": shown, "reason": WHY}
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing))
    fake_openai.reply("Withdrawn.")

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200

    withdrawn = until(
        lambda: (
            (got := rpc.call("execution.get", {"task_id": card["id"]})["card"])["disposition"].get(
                "withdrawn_reason"
            )
            and got
        )
    )
    assert withdrawn["disposition"] == {"kind": "dismissed", "withdrawn_reason": WHY}


def test_only_a_live_card_of_the_named_item_can_be_withdrawn(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    other = an_open_item("linear:other", "Book the pilot room.")
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": other}))
    elsewhere = wake_up(rpc, browser, "one", time.time())
    item = an_open_item()
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            {"action": "withdraw_card", "id": item, "card": elsewhere["id"], "reason": WHY},
        )
    )
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    wake_up(rpc, browser, "two", time.time() + 60)

    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert any("another Open item" in output.get("error", "") for output in outputs)
    assert elsewhere["id"] in {shown["id"] for shown in rpc.call("execution.list")["cards"]}


def test_a_stuck_card_whose_work_already_ended_is_withdrawn_its_stuck_state_cleared(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    with closing(connect()) as database:
        stuck = stuck_cards.raise_card(
            database,
            key="open-item:" + item,
            title="An outcome past its deadline",
            reason="Atlas stopped checking on it: its deadline passed and it isn't done yet.",
            now=time.time(),
            open_item_id=item,
        )
    withdrawing = {"action": "withdraw_card", "id": item, "card": stuck, "reason": WHY}
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    wake_up(rpc, browser, "one", time.time())

    assert refusals(fake_openai) == []
    withdrawn = rpc.call("execution.get", {"task_id": stuck})["card"]
    assert (
        withdrawn["disposition"] == {"kind": "dismissed", "withdrawn_reason": WHY}
        and withdrawn["needs_you"] is False
    )
    assert stuck not in {shown["id"] for shown in rpc.call("execution.list")["cards"]}
    with closing(connect()) as database:
        assert stuck_cards.find(database, stuck) is None


def test_a_withdrawn_cards_draft_ends_at_once_though_its_work_was_stopped_before(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    card, draft, _ = a_card_with_a_draft(datetime.now(UTC), item=item)
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET status='stopped',stop_requested=1 WHERE id=?", (card,))
        database.commit()
    withdrawing = {"action": "withdraw_card", "id": item, "card": card, "reason": WHY}
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    wake_up(rpc, browser, "one", time.time())

    assert refusals(fake_openai) == []
    withdrawn = rpc.call("execution.get", {"task_id": card})["card"]
    assert withdrawn["disposition"] == {"kind": "dismissed", "withdrawn_reason": WHY}
    [ended] = withdrawn["reviews"]
    assert (ended["id"], ended["status"]) == (draft, "dismissed")
    assert rpc.call("approval.list")["cards"] == []


def test_withdrawing_a_card_infers_item_id_when_omitted(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item("linear:pilot-handoff", "Confirm Friday for the pilot.")
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))
    card = wake_up(rpc, browser, "one", time.time())
    withdrawing = {"action": "withdraw_card", "card": card["id"], "reason": WHY}
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing))
    fake_openai.reply("Withdrawn.")

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200

    withdrawn = until(
        lambda: (
            (got := rpc.call("execution.get", {"task_id": card["id"]})["card"])["disposition"].get(
                "withdrawn_reason"
            )
            and got
        )
    )
    assert withdrawn["disposition"] == {"kind": "dismissed", "withdrawn_reason": WHY}
