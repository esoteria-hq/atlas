"""Later news about what a live card already asks joins that card: its own work gets the news as
Atlas's own message and carries on with it (with the user's decision when it waits on one; when
it is still at work, the run with the news waits for it first), and the run that found it brings
no card of its own. Only the item's own live cards can be named (`test_stale_cards_withdrawn.py`:
withdrawing a card whose ask no longer applies)."""

import json
import re
import time
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.memory import lessons
from atlas.memory.lessons import Add, Evidence
from atlas.store import execution_cards, notifications, task_directions, tasks
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import added_item, an_open_item, on_its_item
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Json, Rpc
from tests.api.test_atlas_card_contract import refusals
from tests.api.test_cards_belong_to_open_items import live, wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD, quiet_for, until

NEWS = "Dana also wants the pricing sheet before Friday."
UPDATED = {**RESULT, "text": "The pilot handoff now covers the pricing sheet Dana asked for."}


def live_card(request: Json) -> str:
    """The id of the first live card the latest UpdateOpenItems read in this request shows."""
    for part in reversed(request.get("input", [])):
        if part.get("type") != "function_call_output":
            continue
        output: Json = json.loads(part["output"])
        items = cast(list[Json], output.get("items") or [])
        if items and items[0].get("live_cards"):
            return str(items[0]["live_cards"][0]["id"])
    raise AssertionError("no UpdateOpenItems read showed a live card")


def said_to_the_model(request: Json) -> list[str]:
    return [str(each["content"]) for each in conversation(request) if each.get("role") == "user"]


def carried_on(rpc: Rpc, card_id: str, text: str) -> Json:
    """The card once a follow-up of its own work finished saying `text`."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        card: Json = rpc.call("execution.get", {"task_id": card_id})["card"]
        followups = card["followups"]
        if card["communication"] == text and all(
            each["status"] not in {"ready", "running"} for each in followups
        ):
            return card
        assert time.monotonic() < deadline, json.dumps(card["followups"])
        time.sleep(0.02)


def test_news_about_what_a_live_card_asks_joins_it_and_its_work_carries_on_with_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    fake_openai.reply(
        ToolCall("UpdateOpenItems", file_call({"action": "search", "query": "pilot"}))
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            lambda request: {"join_card": live_card(request), "open_item": item, "text": NEWS},
        )
    )
    fake_openai.reply(ToolCall("PublishResultCard", UPDATED))

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    card = carried_on(rpc, first["id"], UPDATED["text"])

    assert refusals(fake_openai) == []
    assert [shown["id"] for shown in rpc.call("execution.list")["cards"]] == [first["id"]]
    assert live(item) == [first["id"]]
    [followup] = card["followups"]
    told = said_to_the_model(fake_openai.requests[-1])
    assert any(NEWS in words and "not a message from the user" in words for words in told)
    # The earlier look is still the conversation it carries on.
    assert any(RESULT["text"] in json.dumps(part) for part in fake_openai.requests[-1]["input"])
    with closing(connect()) as database:
        task = tasks.find(database, followup["id"])
        assert task is not None and task_directions.rep_instructions(database, task) == []
        assert task.session_id == first["task"]["session_id"]
        assert execution_cards.atlas_initiated(database, task.id)


@pytest.mark.parametrize("named", ["card", "draft"])
def test_news_for_a_card_waiting_on_the_users_decision_never_waits_behind_that_decision(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, named: str
) -> None:
    """Live run 2026-11-15-19-46-15-40107: DocuSign's "All parties have completed" joined the
    card of a reply to Dana still promising the signed copy by Thursday. Its work would read the
    news only once the user decided that draft, so the user saw the wrong draft. The join is
    refused, saying to withdraw the card and bring this work's own with what holds now. Naming
    the card's draft instead withdraws the card the same way, so its work never wakes to redraft
    beside the run with the news (live run 2026-11-15-21-22-35-75457: four drafts to Dana)."""
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    item = an_open_item("linear:pilot-handoff", "Confirm Friday for the pilot.")
    prepared = {**RESULT, "intent": "prepared_action", "open_item": item}
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply(ToolCall("PublishResultCard", prepared))
    assert post(browser, body(when=time.time())).status_code == 200
    card, draft = reviewing(rpc)
    joining = {"join_card": card["id"], "open_item": item, "text": NEWS}
    withdrawn = card["id"] if named == "card" else draft["id"]
    withdrawing = {"action": "withdraw_card", "id": item, "card": withdrawn, "reason": NEWS}
    fake_openai.reply(ToolCall("PublishResultCard", joining))
    fake_openai.reply(ToolCall("UpdateOpenItems", withdrawing))
    fake_openai.reply(comment(account, "Including the pricing sheet Dana asked for."))
    fake_openai.reply(ToolCall("PublishResultCard", {**prepared, **UPDATED}))

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200

    def redone() -> tuple[Json, Json] | None:
        cards = [
            each
            for each in rpc.call("execution.list")["cards"]
            if each["id"] != card["id"] and each["needs_you"] and each.get("reviews")
        ]
        drafts = [each for each in rpc.call("approval.list")["cards"] if each["id"] != draft["id"]]
        return (cards[0], drafts[0]) if cards and drafts else None

    own, redrafted = until(redone)
    errors = [
        json.loads(part["output"]).get("error", "")
        for request in fake_openai.requests
        for part in request.get("input", [])
        if part.get("type") == "function_call_output"
    ]
    assert any(
        "waits on the user's decision" in error and "withdraw_card" in error for error in errors
    )
    old = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert old["task"]["status"] == "stopped" and old["followups"] == []
    assert [each["id"] for each in rpc.call("approval.list")["cards"]] == [redrafted["id"]]
    assert "pricing sheet" in json.dumps(redrafted)
    assert [shown["id"] for shown in rpc.call("execution.list")["cards"]] == [own["id"]]
    assert own["communication"] == UPDATED["text"]


def test_news_for_a_waiting_card_the_user_is_working_on_goes_on_it_as_a_note(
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
    with closing(connect()) as database, database:
        database.execute(
            "UPDATE execution_cards SET discussion_session_id='talking-it-over' WHERE task_id=?",
            (card["id"],),
        )
    fake_openai.reply(
        ToolCall("PublishResultCard", {"join_card": card["id"], "open_item": item, "text": NEWS})
    )

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200

    def noted() -> Json | None:
        found: Json = rpc.call("execution.get", {"task_id": card["id"]})["card"]
        return found if NEWS in (found["communication"] or "") else None

    shown = until(noted)
    assert shown["task"]["status"] == "waiting" and shown["followups"] == []
    assert [each["id"] for each in rpc.call("approval.list")["cards"]] == [draft["id"]]


def test_news_can_join_only_a_live_card_of_the_same_items_own_work(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    other = an_open_item("linear:other", "Book the pilot room.")
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": other}))
    elsewhere = wake_up(rpc, browser, "one", time.time())
    item = an_open_item()
    joining = {"join_card": elsewhere["id"], "open_item": item, "text": NEWS}
    fake_openai.reply(ToolCall("PublishResultCard", joining))
    fake_openai.reply(ToolCall("PublishResultCard", {**joining, "join_card": "no-such-card"}))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    second = wake_up(rpc, browser, "two", time.time() + 60)

    found = cast(list[str], [])
    for request in fake_openai.requests[-3:]:
        found += [
            json.loads(part["output"]).get("error", "")
            for part in cast(list[dict[str, Any]], request["input"])
            if part.get("type") == "function_call_output"
        ]
    assert any("another Open item" in error for error in found)
    assert any("live card" in error for error in found)
    assert second["communication"] == RESULT["text"]
    assert rpc.call("execution.get", {"task_id": elsewhere["id"]})["card"]["followups"] == []


def test_an_items_check_starts_knowing_the_items_live_cards(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    session = rpc.call("session.create")["session_id"]
    tracked = {**TRACKED, "check_at": time.time() + 86400}
    item = perform(fake_openai, rpc, session, tracked)["item"]["id"]
    into_an_ask_box(session)
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))
    card = wake_up(rpc, browser, "one", time.time())
    fake_openai.reply("Nothing changed.")
    before = len(fake_openai.requests)

    with closing(connect()) as database, database:
        database.execute("UPDATE open_items SET check_at=? WHERE id=?", (time.time(), item))
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) == before:
        assert time.monotonic() < deadline
        time.sleep(0.02)

    first = said_to_the_model(fake_openai.requests[-1])[0]
    assert f"card {card['id']}" in first and RESULT["title"] in first


def last_output(request: Json) -> Json:
    """The latest tool result this request carries, as the model reads it."""
    for part in reversed(request.get("input", [])):
        if part.get("type") == "function_call_output":
            return cast(Json, json.loads(part["output"]))
    return {}


def publishes(request: Json) -> list[Json]:
    """What each PublishResultCard call this request carries answered, in order."""
    calls = {
        part["call_id"]
        for part in request.get("input", [])
        if part.get("type") == "function_call" and part.get("name") == "PublishResultCard"
    }
    return [
        json.loads(part["output"])
        for part in request.get("input", [])
        if part.get("type") == "function_call_output" and part.get("call_id") in calls
    ]


def test_work_waiting_on_the_user_follows_each_refusal_to_an_accepted_card_in_one_retry(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    """Live run 2026-11-14-23-51-44-89437: a Wake-up whose own draft waited on the user was told
    to join its item's card, then, joining it, to publish without join_card, four times over."""
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    prepared = {**UPDATED, "intent": "prepared_action", "open_item": item}
    joining = {"join_card": first["id"], "open_item": item, "text": NEWS}

    def follow(request: Json) -> Json:
        named = re.search(r"join_card ([0-9a-f]{32})", str(last_output(request).get("error")))
        return {**joining, "join_card": named[1]} if named else prepared

    def refused(request: Json) -> bool:
        said = publishes(request)
        return bool(said) and "error" in said[-1] and last_output(request) == said[-1]

    before = len(fake_openai.requests)
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply(ToolCall("PublishResultCard", joining))
    for _ in range(4):
        fake_openai.reply(ToolCall("PublishResultCard", follow), when=refused)
    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200

    own, _ = reviewing(rpc, None)

    def ended() -> Json | None:
        card: Json = rpc.call("execution.get", {"task_id": own["id"]})["card"]
        looped = any(len(publishes(each)) > 4 for each in fake_openai.requests[before:])
        return card if card["communication"] or looped else None

    card = until(ended)
    errors = [each["error"] for each in publishes(fake_openai.requests[-1]) if "error" in each]
    assert len(errors) <= 1, errors
    assert own["id"] != first["id"] and card["communication"] == UPDATED["text"]


LATER = "Dana's legal team needs the signed form as well."
OTHER_ISSUE = "33333333-3333-4333-8333-333333333333"


def another_issue(when: float) -> bytes:
    """A change to another Linear issue, one the item doesn't cite."""
    event = json.loads(body(when=when))
    event["data"]["id"] = OTHER_ISSUE
    return json.dumps(event).encode()


def told_later(request: Json) -> bool:
    """The request of the run carrying the later news on, which it reads as Atlas's message."""
    return any(LATER in words for words in said_to_the_model(request))


def parked() -> bool:
    """Whether a call of a run waited for other work on its Open item before it ran."""
    with closing(connect()) as database:
        return bool(
            database.execute(
                "SELECT 1 FROM task_steps WHERE output LIKE '%is working on Open item%'"
            ).fetchone()
        )


def carries_on_after_waiting(request: Json) -> bool:
    """A request of a run that waited for other work on its Open item and now carries on."""
    return "is working on Open item" in json.dumps(conversation(request))


def test_news_for_a_card_whose_work_is_at_work_reaches_it_once_that_work_ends(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    fake_openai.reply(
        ToolCall("PublishResultCard", {"join_card": first["id"], "open_item": item, "text": NEWS})
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Read the pricing sheet",
            },
        )
    )
    fake_openai.reply("Handed off.")
    helper = Hold()
    fake_openai.reply(
        helper,
        "The sheet is ready.",
        when=lambda request: "Your assignment:" in prompt_sent(request),
    )
    assert post(browser, body(when=time.time() + 30), delivery="two").status_code == 200
    helper.wait_reached()
    later = {"join_card": first["id"], "open_item": item, "text": LATER}
    try:
        fake_openai.reply(ToolCall("PublishResultCard", later))
        assert post(browser, another_issue(time.time() + 60), delivery="three").status_code == 200
        assert until(parked), "the later news's run joined a card whose work was at work"
        assert quiet_for(0.75, lambda: any(told_later(each) for each in fake_openai.requests))
        fake_openai.reply("The handoff covers the sheet.")
        fake_openai.reply(ToolCall("PublishResultCard", later), when=carries_on_after_waiting)
        fake_openai.reply("The handoff covers the signed form too.", when=told_later)
    finally:
        helper.release()

    told = until(lambda: [each for each in fake_openai.requests if told_later(each)])[0]
    assert refusals(fake_openai) == []
    assert any(NEWS in json.dumps(part) for part in told["input"])
    followups = rpc.call("execution.get", {"task_id": first["id"]})["card"]["followups"]
    assert {each["session_id"] for each in followups} == {first["task"]["session_id"]}


def test_news_doesnt_start_a_cards_work_again_while_the_queue_is_full(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    # Only the run that found the news fits in the queue.
    paths.config_file().write_text("execution:\n  queued_tasks: 1\n")
    joining = {"join_card": first["id"], "open_item": item, "text": NEWS}
    fake_openai.reply(ToolCall("PublishResultCard", joining))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))
    fake_openai.reply("The item's card stays as it is; nothing new to show.")
    before = len(fake_openai.requests)

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < before + 3:
        assert time.monotonic() < deadline
        time.sleep(0.02)

    assert any("queue is full" in refused for refused in refusals(fake_openai))
    # Nor can it put the news on a second card: the item has its one.
    assert any("already has its card" in refused for refused in refusals(fake_openai))
    assert rpc.call("execution.get", {"task_id": first["id"]})["card"]["followups"] == []


def learned_quietly() -> None:
    """A lesson to bring a kind quietly, the reason a quiet card needs."""
    at = datetime.now(UTC)
    lessons.edit(
        [
            Add(
                "bring_less",
                "Podcast invitations: bring them quietly; the user left five alone.",
                Evidence(at.date(), at.date(), 5, 0, 0, ()),
                "five seen, none acted on",
            )
        ],
        by="review",
        now=at,
        forgotten=lambda _: False,
    )


@pytest.mark.parametrize("again", ["", "The user left the last five podcast invitations alone."])
def test_a_quiet_cards_work_carrying_on_with_news_decides_again_how_its_card_arrives(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, again: str
) -> None:
    """Live run 2026-11-19-16-06-55-78590: a podcast invitation's card came quietly for a lesson,
    the user then took the lesson back, and the next invitation's news joined that card. Its
    work drafted the reply with no notice, the old quiet still standing. Quiet was Atlas's word
    for the card as it was: the run that carries it on with news decides again, and rings under
    the day's number unless it says quiet once more."""
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    item = an_open_item("linear:pilot-handoff", "Confirm Friday for the pilot.")
    learned_quietly()
    quietly = {**RESULT, "open_item": item, "quiet": "The user rarely acts on this kind."}
    fake_openai.reply(ToolCall("PublishResultCard", quietly))
    first = wake_up(rpc, browser, "one", time.time())
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    prepared = {**UPDATED, "intent": "prepared_action", "open_item": item}
    fake_openai.reply(
        ToolCall("PublishResultCard", {"join_card": first["id"], "open_item": item, "text": NEWS})
    )
    fake_openai.reply(comment(account, "Including the pricing sheet Dana asked for."))
    fake_openai.reply(
        ToolCall("PublishResultCard", {**prepared, "quiet": again} if again else prepared)
    )

    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    card, draft = reviewing(rpc, first["id"])

    notices = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    rang = [(n["execution_id"], n["kind"], n["heading"]) for n in notices]
    assert rang == ([] if again else [(card["id"], "approval", draft["heading"])])
    with closing(connect()) as database:
        assert notifications.quiet_reason(database, card["id"]) == (again or None)
