"""A Wake-up that closes an Open item, merging it into another, hands the merged item's card to the
kept item in code: it stays in front of the user with its pending review, now the kept item's, its
waiting work untouched, and the kept item's own card stays too
(docs/adr/2026-11-14-an-open-item-owns-its-works-card-from-the-first-write.md). A close of any
other kind takes the card: `test_closed_item_withdraws_its_card.py`."""

import time
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas.store import execution_cards
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_cards_belong_to_open_items import live, wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD


def until(check: Any) -> Any:
    deadline = time.monotonic() + HANG_GUARD
    while not (found := check()):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return found


def belongs_to(card: str) -> str | None:
    with closing(connect()) as database:
        found = execution_cards.find(database, card)
    return found.open_item_id if found else None


def test_a_wake_up_merging_an_item_hands_its_card_to_the_kept_item(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    kept = an_open_item("linear:pilot-friday", "Settle Friday for the pilot.")
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": kept}))
    kept_card = wake_up(rpc, browser, "one", time.time())["id"]
    merged = an_open_item("linear:pilot-handoff", "Confirm Friday for the pilot.")
    prepared = {**RESULT, "intent": "prepared_action", "open_item": merged}
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply(ToolCall("PublishResultCard", prepared))
    assert post(browser, body(when=time.time() + 30), delivery="two").status_code == 200
    card, draft = reviewing(rpc)
    merging = {"action": "close", "id": merged, "why": f"merged into {kept}", "evidence": "Same."}
    fake_openai.reply(ToolCall("UpdateOpenItems", merging))
    fake_openai.reply("Merged the pilot hand-off into Friday's item.")

    assert post(browser, body(when=time.time() + 60), delivery="three").status_code == 200

    until(lambda: belongs_to(card["id"]) == kept)
    assert set(live(kept)) == {kept_card, card["id"]} and live(merged) == []
    assert [each["id"] for each in rpc.call("approval.list")["cards"]] == [draft["id"]]
    handed = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert handed["withdrawn_reason"] is None
    assert handed["task"]["status"] == "waiting"
