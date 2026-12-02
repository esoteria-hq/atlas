"""Later work of Atlas's own withdraws a draft its earlier work proposed and left waiting, when the
draft is now wrong: one Wake-up proposed an email to Dana and waits on it; the next Wake-up names
that draft's id (as what already waits named it) with the item the earlier work's card belongs
to, and only the newer card waits (live 2026-11-14, run
2026-11-14-07-56-05-91292). A draft of work the user asked for, one the user changed, or one named
with another item stays, and the refusal says it still waits."""

import json
import time
from contextlib import closing
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from atlas.store import approvals, execution_cards, open_items, tasks
from atlas.store.db import connect
from atlas.store.sessions import Source
from tests.api.atlas_card_results import RESULT
from tests.api.card_drafts import a_draft_by
from tests.api.document_records import work
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Json, Rpc
from tests.api.test_cards_belong_to_open_items import wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_notifications import comment
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import until

EARLIER = "Northwind's pilot order form came back signed"
WHY = "Dana says Northwind's legal team still needs the signed form, so the kickoff note is wrong."


def earlier_work(
    source: Source = "event", *, origin_kind: str | None = "event"
) -> tuple[str, str, str]:
    """Atlas's earlier work (a Wake-up of an event, by default) that opened an Open item, which
    took its card as its first write does, and proposed a new email to Dana, waiting on it with
    no card of its own shown yet: (its task, the draft, the item)."""
    task = work(source, EARLIER, datetime.now(UTC))
    now = time.time()
    with closing(connect()) as database:
        database.execute("UPDATE tasks SET toolset='proactive' WHERE id=?", (task.id,))
        if origin_kind is not None:
            database.execute(
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
                "origin_id) VALUES(?,NULL,?,?,?,'observation')",
                (task.id, "Confirm Northwind's signed pilot", now, origin_kind),
            )
        item = open_items.add(
            database,
            {
                "goal_key": f"northwind-kickoff-{task.id}",
                "text": "Northwind pilot signed: kickoff to schedule",
                "done_when": "The pilot kickoff has happened.",
                "waiting_on": "user",
                "check_at": None,
            },
            evidence="DocuSign says every party completed the order form.",
            task_id=task.id,
            now=now,
        ).id
        execution_cards.claim(database, task.id, item)
        draft = a_draft_by(
            database,
            task,
            "dana@northwind.io",
            "Northwind pilot - all signed, here's what happens next",
            "Hi Dana,\n\nThe order form came back fully signed. Who should join a kickoff?",
            now,
        )
        database.commit()
    return task.id, draft, item


def withdrawing(item: str, draft: str) -> ToolCall:
    return ToolCall(
        "UpdateOpenItems",
        {"action": "withdraw_card", "id": item, "card": draft, "reason": WHY},
        call_id="withdraw-the-draft",
    )


def output_of(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            part["output"]
            for request in reversed(fake_openai.requests)
            for part in conversation(request)
            if part.get("call_id") == call_id and part["type"] == "function_call_output"
        )
    )


def draft_of(rpc: Rpc, task_id: str, draft: str) -> Json:
    reviews = rpc.call("execution.get", {"task_id": task_id})["card"]["reviews"]
    return next(review for review in reviews if review["id"] == draft)


def resumed(request: Json) -> bool:
    return EARLIER in json.dumps(request.get("input"))


def test_later_work_withdraws_the_waiting_draft_its_earlier_work_proposed(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    earlier, draft, item = earlier_work()
    fake_openai.reply("Dana's draft was withdrawn; nothing more to do.", when=resumed)
    fake_openai.reply(withdrawing(item, draft))
    fake_openai.reply(comment(account, "Sending the signed order form to Dana's legal team."))

    assert post(browser, body(when=time.time())).status_code == 200

    later = until(
        lambda: [
            card
            for card in rpc.call("execution.list")["cards"]
            if card["id"] != earlier and card["needs_you"] and card.get("reviews")
        ]
    )[0]
    [newer] = later["reviews"]
    assert [card["id"] for card in rpc.call("approval.list")["cards"]] == [newer["id"]]
    withdrawn = draft_of(rpc, earlier, draft)
    assert (withdrawn["status"], withdrawn["decided_by"], withdrawn["problem"]) == (
        "dismissed",
        None,
        WHY,
    )
    assert withdrawn["outcome"]["state"] == "withdrawn"
    said = output_of(fake_openai, "withdraw-the-draft")
    assert said["withdrawn"] is True and "error" not in said
    told = until(lambda: [request for request in fake_openai.requests if resumed(request)])
    assert "withdrawn by Atlas: " + WHY in json.dumps(told[0]["input"])
    with closing(connect()) as database:
        work = tasks.find(database, earlier)
        assert work is not None and work.wait_reason != "approval"


def test_a_draft_named_with_the_item_its_items_were_merged_into_is_withdrawn(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    earlier, draft, item = earlier_work()
    kept = an_open_item("northwind-order-form", "Dana needs the signed order form.")
    fake_openai.reply("Dana's draft was withdrawn; nothing more to do.", when=resumed)
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            {
                "action": "close",
                "id": item,
                "why": f"merged into {kept}",
                "evidence": "Both items track the same Northwind order form.",
            },
        )
    )
    fake_openai.reply(withdrawing(kept, draft))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": kept}))

    wake_up(rpc, browser, "one", time.time())

    assert output_of(fake_openai, "withdraw-the-draft")["withdrawn"] is True
    assert draft not in {card["id"] for card in rpc.call("approval.list")["cards"]}
    assert draft_of(rpc, earlier, draft)["problem"] == WHY


def elsewhere() -> str:
    """An item the later Wake-up's own card goes on: the draft's item already has its card, the
    earlier work's, still waiting on the user."""
    return an_open_item("northwind-legal", "Northwind's legal team needs the signed form.")


def refused(rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, item: str, draft: str) -> str:
    """The error the next Wake-up's withdrawal of `draft` named with `item` gets, once the
    Wake-up ended, its own card on an item of its own; the draft still waits."""
    fake_openai.reply(withdrawing(item, draft))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": elsewhere()}))
    wake_up(rpc, browser, "one", time.time())
    error = output_of(fake_openai, "withdraw-the-draft").get("error")
    assert error, "the withdrawal went through"
    assert draft in {card["id"] for card in rpc.call("approval.list")["cards"]}
    return str(error)


def test_a_draft_the_user_changed_stays(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    _, draft, item = earlier_work()
    with closing(connect()) as database:
        card = approvals.find_card(database, draft)
        assert card is not None
        approvals.revise(database, draft, {**card.payload, "body": "Hi Dana, my own words."})
        database.commit()

    error = refused(rpc, browser, fake_openai, item, draft)

    assert "The user changed that draft" in error and "still waits" in error


def test_a_draft_of_the_users_chat_stays(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    _, draft, item = earlier_work("chat", origin_kind=None)

    error = refused(rpc, browser, fake_openai, item, draft)

    assert "work the user asked for" in error and "still waits" in error


def test_a_draft_named_with_another_item_stays_and_the_refusal_names_its_item(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    _, draft, item = earlier_work()
    other = an_open_item()

    error = refused(rpc, browser, fake_openai, other, draft)

    assert item in error and "still waits" in error


def test_a_card_that_is_no_waiting_draft_is_not_withdrawn_this_way(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    _, draft, item = earlier_work()
    with closing(connect()) as database:
        approvals.dismiss(database, draft, now=time.time(), by=None, problem="Gone already.")
        database.commit()
    fake_openai.reply(withdrawing(item, draft))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": elsewhere()}))

    wake_up(rpc, browser, "one", time.time())

    error = output_of(fake_openai, "withdraw-the-draft")["error"]
    assert "Only a draft still waiting for the user" in error
