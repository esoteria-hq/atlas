"""The rebuilt proactivity's acceptance story (.scratch/proactivity/spec.md, "Required acceptance
tests"), through the engine: a failing CI check is found and carded on its Open item; a new failure
of the same problem joins that card instead of making another; Not now keeps it set aside while the
news still lands on it; Stop stops the item; the fix is checked, the card withdrawn and the item
closed into CLOSED_ITEMS.md. And what the user was already told is in front of the next run, so a
reworded repeat can be told apart."""

import json
import time
from contextlib import closing

from fastapi.testclient import TestClient

from atlas import paths
from atlas.store import execution_cards
from atlas.store.db import connect
from tests.api.open_item_cards import added_item, on_its_item
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Json, Rpc
from tests.api.test_cards_belong_to_open_items import live, wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_news_joins_a_card import carried_on
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

CI: Json = {
    "action": "add",
    "goal_key": "ci-desktop-lint",
    "text": "Main's desktop lint keeps failing",
    "done_when": "Main's desktop lint is green.",
    "next": "Find the failing step.",
    "waiting_on": "user",
    "check_at": None,
    "evidence": "GitHub: desktop lint failed on main.",
}
FOUND: Json = {
    "title": "Main's desktop lint fails on five annotations",
    "text": "The failing step is the typecheck; five annotations are missing in the renderer.",
    "category": "answer",
    "reason": "Main stays red until it's fixed.",
}
AGAIN = "Desktop lint failed again on the next commit, the same five annotations."
UPDATED = {**FOUND, "text": "Still the same five annotations; the next commit didn't fix them."}


def outputs(fake_openai: FakeOpenAI, start: int) -> list[Json]:
    found: list[Json] = []
    for request in fake_openai.requests[start:]:
        for part in request.get("input", []):
            if part.get("type") == "function_call_output":
                found.append(json.loads(part["output"]))
    return found


def test_a_failing_ci_check_is_one_card_from_finding_to_fixed(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    # 1 Found: the failure is diagnosed and carded on its Open item.
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(CI)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(FOUND)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    assert live(item) == [first["id"]]

    # 2 Same problem: a second card for the item is refused, and the news joins the first.
    start = len(fake_openai.requests)
    fake_openai.reply(ToolCall("PublishResultCard", {**FOUND, "open_item": item}))
    fake_openai.reply(
        ToolCall("PublishResultCard", {"join_card": first["id"], "open_item": item, "text": AGAIN})
    )
    fake_openai.reply(ToolCall("PublishResultCard", UPDATED))
    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    carried_on(rpc, first["id"], UPDATED["text"])
    assert any(
        "already has its card" in str(each.get("error")) for each in outputs(fake_openai, start)
    )
    assert live(item) == [first["id"]]

    # 3 Not now: the card is set aside, and still holds its item's one card.
    rpc.call("execution.attention", {"task_id": first["id"], "action": "not_now"})
    assert live(item) == []
    with closing(connect()) as database:
        held = execution_cards.item_card(database, item, besides="another-run", now=time.time())
    assert held == first["id"]

    # 4 Stopped: the user stops it; its block says so and only they resume it.
    rpc.call("execution.attention", {"task_id": first["id"], "action": "back_now"})
    rpc.call("execution.attention", {"task_id": first["id"], "action": "stop_tracking"})
    assert "- Tracking: stopped (The user stopped it.)" in paths.open_items_file().read_text()

    # 5 Resolved: once the fix is checked, the item closes into CLOSED_ITEMS.md with why.
    session = rpc.call("session.create")["session_id"]
    closed = perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": item, "why": "done", "evidence": "Main's lint is green again."},
    )
    assert closed["item"]["status"] == "fulfilled"
    assert item not in paths.open_items_file().read_text()
    assert f"(id: {item})" in paths.closed_items_file().read_text()


def test_what_the_user_was_told_is_in_front_of_the_next_run(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(CI)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(FOUND)))
    wake_up(rpc, browser, "one", time.time())

    item = added_item(fake_openai.requests[-1])
    fake_openai.reply(ToolCall("UpdateOpenItems", {"action": "read", "id": item}))
    fake_openai.reply("Already told, nothing new: staying quiet.")
    start = len(fake_openai.requests)
    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (read := [o for o in outputs(fake_openai, start) if "block" in o]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "- Already told: " in read[0]["block"]
    assert FOUND["title"] in read[0]["block"]
