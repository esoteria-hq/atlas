"""Proof suite, a card's work and a run on its Open item: the user's Send pressed while another
Wake-up works the same item carries the card's work on only once that run ends, and it sees what
that run did; the run with news for a card whose work is still at work waits for that work once
it reaches the item, then carries the card on in a follow-up
(docs/adr/2026-11-15-one-run-per-open-item.md)."""

import json
import time

from fastapi.testclient import TestClient

from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import added_item, on_its_item
from tests.api.open_item_writes import file_call
from tests.api.rpc import Json, Rpc
from tests.api.test_answers_wait_for_the_items_run import an_item_citing
from tests.api.test_cards_belong_to_open_items import wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_news_joins_a_card import (
    OTHER_ISSUE,
    another_issue,
    carries_on_after_waiting,
    parked,
    said_to_the_model,
)
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import quiet_for, until

CONFIRMING = "Confirming Friday for the pilot."
LATER = "The customer moved the pilot to Monday."
EARLIER = "Dana asked for the pricing sheet."
NEWS = "Dana also wants the pricing sheet before Friday."


def _sent(request: Json) -> bool:
    """A request of the card's work carrying on once the user's Send went."""
    return "comment-confirming" in json.dumps(request.get("input"))


def test_send_pressed_while_the_items_wake_up_runs_waits_then_sees_its_result(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    item = an_item_citing(account, OTHER_ISSUE)
    prepared = {**RESULT, "intent": "prepared_action", "open_item": item}
    fake_openai.reply(comment(account, CONFIRMING))
    fake_openai.reply(ToolCall("PublishResultCard", prepared))
    assert post(browser, body(when=time.time())).status_code == 200
    card, draft = reviewing(rpc)
    # A later change on the item: its Wake-up, held mid-run, puts its news on the item's card.
    later = Hold()
    fake_openai.reply(
        later,
        ToolCall("PublishResultCard", {"join_card": card["id"], "open_item": item, "text": LATER}),
    )

    assert post(browser, another_issue(time.time() + 60), delivery="two").status_code == 200
    later.wait_reached()
    try:
        before = len(fake_openai.requests)
        fake_openai.reply("Friday is confirmed.", when=_sent)
        rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
        until(
            lambda: (
                rpc.call("execution.get", {"task_id": card["id"]})["card"]["task"]["status"]
                == "ready"
            )
        )
        assert quiet_for(0.75, lambda: len(fake_openai.requests) > before)
    finally:
        later.release()

    until(lambda: any(_sent(r) for r in fake_openai.requests[before:]))
    # The card's work, carried on after the later run, is told that run's news.
    told = until(
        lambda: [
            n
            for n, r in enumerate(fake_openai.requests)
            if any(LATER in words for words in said_to_the_model(r))
        ]
    )
    # Only after the later run held (its one request is the last before `before`).
    assert min(told) >= before, (told, before)
    assert [c["id"] for c in rpc.call("execution.list")["cards"]] == [card["id"]]


def _told_news(request: Json) -> bool:
    return any(NEWS in words for words in said_to_the_model(request))


def test_news_for_a_card_whose_work_is_at_work_is_carried_on_after_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    # The card's work: it writes its item and card.
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    # Earlier news on its issue carries the card's work on, which hands the rest to a helper,
    # held: the card's work is at work.
    fake_openai.reply(
        ToolCall(
            "PublishResultCard", {"join_card": first["id"], "open_item": item, "text": EARLIER}
        )
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Read the sheet"},
        )
    )
    fake_openai.reply("Handed off.")
    helper = Hold()
    fake_openai.reply(
        helper, "The sheet is ready.", when=lambda r: "Your assignment:" in prompt_sent(r)
    )
    assert post(browser, body(when=time.time() + 30), delivery="two").status_code == 200
    helper.wait_reached()
    try:
        # News on another issue, which the card's item doesn't cite: its Wake-up waits for the
        # card's work once it reaches the item, then joins the card.
        joining = {"join_card": first["id"], "open_item": item, "text": NEWS}
        fake_openai.reply(ToolCall("PublishResultCard", joining))
        assert post(browser, another_issue(time.time() + 60), delivery="three").status_code == 200
        assert until(parked)
        assert quiet_for(0.75, lambda: any(_told_news(r) for r in fake_openai.requests))
        fake_openai.reply("The handoff covers the sheet.")
        fake_openai.reply(ToolCall("PublishResultCard", joining), when=carries_on_after_waiting)
        fake_openai.reply("The handoff covers Dana's ask too.", when=_told_news)
    finally:
        helper.release()

    until(lambda: any(_told_news(r) for r in fake_openai.requests))
    shown = [c["id"] for c in rpc.call("execution.list")["cards"]]
    assert shown == [first["id"]], shown
