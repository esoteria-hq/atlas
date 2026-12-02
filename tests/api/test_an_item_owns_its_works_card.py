"""An Open item owns the card of Atlas's own work from the work's first write of it
(.scratch/acts-ahead/issues/01-an-item-owns-its-works-card-from-the-first-write.md): a Wake-up
that wrote its item and waits on a draft shows on the item's Live card line, so closing the item
from other work takes the draft with it, and merging the item hands the card to the item it was
merged into, where later work joins or withdraws it. A run's later writes to another item leave
its card where it is, and the user's own work claims no card."""

import json
import time
from contextlib import closing
from typing import cast

import pytest
from fastapi.testclient import TestClient

from atlas.store import execution_cards, open_items, open_items_file, sessions, tasks
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.card_drafts import a_draft_by
from tests.api.open_item_cards import an_open_item
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.api.test_cards_belong_to_open_items import live, wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import until

SECOND = {
    **TRACKED,
    "goal_key": "linear:pricing-sheet",
    "text": "Dana wants the pricing sheet before Friday.",
    "done_when": "Dana has the pricing sheet.",
}
NEWS = "Dana also wants the pricing sheet before Friday."


def written(fake_openai: FakeOpenAI) -> list[str]:
    """The Open items the runs' UpdateOpenItems calls wrote, by id, in the order first written."""
    found: list[str] = []
    for request in fake_openai.requests:
        for part in conversation(request):
            if part.get("type") != "function_call_output":
                continue
            output: object = json.loads(part["output"])
            item = cast(Json, output).get("item") if isinstance(output, dict) else None
            if isinstance(item, dict) and (identifier := str(cast(Json, item)["id"])) not in found:
                found.append(identifier)
    return found


def card_item(card: str) -> str | None:
    with closing(connect()) as database:
        found = execution_cards.find(database, card)
    assert found is not None
    return found.open_item_id


def block(item: str) -> str:
    with closing(connect()) as database:
        found = open_items_file.block_of(database, item, now=time.time())
    assert found is not None
    return found


def waiting_wake_up(rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI) -> tuple[Json, str]:
    """A Wake-up that wrote its Open item, then proposed a comment and waits on it with no card
    published: (its card, its item)."""
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(comment(account, "Confirming Friday for the pilot handoff."))
    assert post(browser, body(when=time.time())).status_code == 200
    card, _ = reviewing(rpc)
    [item] = written(fake_openai)
    return card, item


def later_wake_up(browser: TestClient, delivery: str) -> None:
    assert post(browser, body(when=time.time() + 60), delivery=delivery).status_code == 200


def output_of(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        until(
            lambda: next(
                (
                    part["output"]
                    for request in reversed(fake_openai.requests)
                    for part in conversation(request)
                    if part.get("call_id") == call_id and part["type"] == "function_call_output"
                ),
                None,
            )
        )
    )


def withdrawn_reason(rpc: Rpc, card: str) -> str | None:
    return rpc.call("execution.get", {"task_id": card})["card"]["withdrawn_reason"]


def test_a_wake_up_that_wrote_its_item_and_waits_on_a_draft_is_its_items_live_card(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, item = waiting_wake_up(rpc, browser, fake_openai)

    assert card_item(card["id"]) == item
    assert live(item) == [card["id"]]
    assert f"Live card: {card['id']}" in block(item)


def test_a_wake_up_that_wrote_its_item_publishes_on_it_without_naming_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))

    card = wake_up(rpc, browser, "one", time.time())

    [item] = written(fake_openai)
    assert refusals(fake_openai) == []
    assert live(item) == [card["task"]["id"]]
    assert RESULT["title"] in block(item).split("Already told:")[1]


@pytest.mark.parametrize(("why", "said"), [("done", "done"), ("not needed", "not needed")])
def test_closing_the_item_from_other_work_withdraws_its_waiting_draft(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, why: str, said: str
) -> None:
    card, item = waiting_wake_up(rpc, browser, fake_openai)
    [draft] = rpc.call("approval.list")["cards"]
    session = rpc.call("session.create")["session_id"]

    perform(
        fake_openai,
        rpc,
        session,
        {"action": "close", "id": item, "why": why, "evidence": "The user said it's settled."},
    )

    assert until(lambda: withdrawn_reason(rpc, card["id"])) == f"Its Open item closed: {said}."
    assert rpc.call("approval.list")["cards"] == []
    with closing(connect()) as database:
        found = execution_cards.reviews(database, card["id"])
        status = database.execute("SELECT status FROM approvals WHERE id=?", (draft["id"],))
        assert found == [draft["id"]] and status.fetchone()[0] == "dismissed"


def merged(rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI) -> tuple[Json, str, str]:
    """A waiting Wake-up's item closed by a later Wake-up as merged into another item: (the
    waiting card, its first item, the item it was merged into)."""
    card, item = waiting_wake_up(rpc, browser, fake_openai)
    kept = an_open_item("northwind-order-form", "Dana needs the signed order form.")
    closing_it = {
        "action": "close",
        "id": item,
        "why": f"merged into {kept}",
        "evidence": "Both items track the same pilot handoff.",
    }
    fake_openai.reply(ToolCall("UpdateOpenItems", closing_it, call_id="merge"))
    fake_openai.reply("Merged the duplicate item; nothing else to do.")
    later_wake_up(browser, "two")
    assert "error" not in output_of(fake_openai, "merge")
    return card, item, kept


def test_merging_an_item_hands_its_waiting_card_to_the_item_it_was_merged_into(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, item, kept = merged(rpc, browser, fake_openai)

    assert withdrawn_reason(rpc, card["id"]) is None
    assert card_item(card["id"]) == kept
    assert live(kept) == [card["id"]] and live(item) == []
    assert f"Live card: {card['id']}" in block(kept)
    assert len(rpc.call("approval.list")["cards"]) == 1


@pytest.mark.parametrize("named_with", ["kept", "merged"])
def test_later_work_withdraws_a_merged_items_card_by_its_id(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, named_with: str
) -> None:
    card, item, kept = merged(rpc, browser, fake_openai)
    named = kept if named_with == "kept" else item
    withdrawing = {
        "action": "withdraw_card",
        "id": named,
        "card": card["id"],
        "reason": "Dana already has the order form.",
    }
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing, call_id="withdraw"))
    fake_openai.reply("Withdrew the stale card.")

    later_wake_up(browser, "three")

    said = output_of(fake_openai, "withdraw")
    assert said.get("withdrawn") is True, said
    assert until(lambda: withdrawn_reason(rpc, card["id"])) == "Dana already has the order form."
    assert rpc.call("approval.list")["cards"] == []


def test_later_work_withdraws_a_merged_items_waiting_draft_by_its_approval_id(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, _, kept = merged(rpc, browser, fake_openai)
    with closing(connect()) as database:
        work = tasks.find(database, card["id"])
        assert work is not None
        draft = a_draft_by(
            database, work, "dana@northwind.io", "Pilot handoff", "Hi Dana,", time.time()
        )
        database.commit()
    withdrawing = {
        "action": "withdraw_card",
        "id": kept,
        "card": draft,
        "reason": "Dana's legal team needs the signed form first.",
    }
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing, call_id="withdraw"))
    fake_openai.reply("Withdrew the stale draft.")

    later_wake_up(browser, "three")

    said = output_of(fake_openai, "withdraw")
    assert said.get("withdrawn") is True, said
    assert draft not in {each["id"] for each in rpc.call("approval.list")["cards"]}


def test_later_news_for_a_merged_items_waiting_card_names_the_item_it_went_to(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, _, kept = merged(rpc, browser, fake_openai)
    joining = {"join_card": card["id"], "open_item": kept, "text": NEWS}
    fake_openai.reply(ToolCall("PublishResultCard", joining, call_id="join"))
    fake_openai.reply("Recorded the news on the item.")

    later_wake_up(browser, "three")

    refused = str(output_of(fake_openai, "join").get("error"))
    assert f"withdraw_card (id {kept}, card {card['id']})" in refused
    assert not told(card["task"]["session_id"])
    shown = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert shown["task"]["status"] == "waiting" and withdrawn_reason(rpc, card["id"]) is None


def told(session: str) -> bool:
    with closing(connect()) as database:
        messages = sessions.active_messages(database, session)
    return any(NEWS in message.content for message in messages)


def test_a_run_that_writes_a_second_item_keeps_its_card_on_its_first(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(SECOND)))
    fake_openai.reply(comment(account, "Confirming Friday for the pilot handoff."))

    assert post(browser, body(when=time.time())).status_code == 200
    card, _ = reviewing(rpc)

    first, second = written(fake_openai)
    assert card_item(card["id"]) == first
    assert live(first) == [card["id"]] and live(second) == []


def quiet_wake_up() -> str | None:
    """The Wake-up that ended quietly, with no Open item, by its card's id."""
    with closing(connect()) as database:
        row = database.execute(
            "SELECT c.task_id FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
            "WHERE c.origin_kind='event' AND t.status='completed'"
        ).fetchone()
    return str(row[0]) if row else None


def test_the_users_discussion_of_a_card_writing_an_item_claims_no_card(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply("Nothing here needs the user.")
    assert post(browser, body(when=time.time())).status_code == 200
    card = until(quiet_wake_up)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED), call_id="write"))
    fake_openai.reply("Tracking it.")

    rpc.call("execution.ask", {"task_id": card, "text": "Keep track of the handoff."})

    assert "error" not in output_of(fake_openai, "write")
    [item] = written(fake_openai)
    assert card_item(card) is None
    assert live(item) == []


def test_the_users_chat_writing_an_item_claims_no_card(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    session = rpc.call("session.create")["session_id"]

    written = perform(fake_openai, rpc, session, TRACKED)

    item = written["item"]["id"]
    with closing(connect()) as database:
        claimed = database.execute(
            "SELECT task_id FROM execution_cards WHERE open_item_id=?", (item,)
        ).fetchall()
        assert open_items.get(database, item) is not None
    assert claimed == []
