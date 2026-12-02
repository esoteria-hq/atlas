"""An Open item has one card (.scratch/proactivity/spec.md): a second card for it is refused and
its news joins the first; every question on Atlas's own card names its item; and the item's block
in OPEN_ITEMS.md keeps what the user was told and asked."""

import time

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import added_item, on_its_item
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc, RpcError
from tests.api.test_cards_belong_to_open_items import live, wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD, until

SECOND = {**RESULT, "title": "Two more prospects hired leads", "text": "Hooli and Pied Piper too."}


def errors_after(fake_openai: FakeOpenAI, start: int) -> list[str]:
    import json

    return [
        json.loads(part["output"]).get("error", "")
        for request in fake_openai.requests[start:]
        for part in request.get("input", [])
        if part.get("type") == "function_call_output"
    ]


def test_a_second_card_for_an_item_is_refused_and_its_news_joins_the_first(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    first = wake_up(rpc, browser, "one", time.time())
    item = added_item(fake_openai.requests[-1])
    assert "- Already told: " in paths.open_items_file().read_text()
    assert RESULT["title"] in paths.open_items_file().read_text()

    start = len(fake_openai.requests)
    fake_openai.reply(ToolCall("PublishResultCard", {**SECOND, "open_item": item}))
    fake_openai.reply("Joined the first card instead.")
    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not any("already has its card" in e for e in errors_after(fake_openai, start)):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert live(item) == [first["id"]]


def test_a_question_naming_its_item_is_kept_as_a_decision_asked(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    asked = {"questions": [{"question": "Send Dana the pricing sheet?", "options": ["Yes", "No"]}]}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(
        ToolCall("AskUserQuestion", lambda request: {**asked, "open_item": added_item(request)})
    )
    assert post(browser, body(when=time.time()), delivery="ask").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not [c for c in rpc.call("execution.list")["cards"] if c["needs_you"]]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert (
        '- Decisions asked: "Send Dana the pricing sheet?"' in paths.open_items_file().read_text()
    )


def a_card_on_its_item(rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI) -> tuple[str, str]:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    card = wake_up(rpc, browser, "one", time.time())
    return card["id"], added_item(fake_openai.requests[-1])


def test_pause_on_a_card_pauses_its_item(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store import open_items
    from atlas.store.db import connect

    card, item = a_card_on_its_item(rpc, browser, fake_openai)
    assert rpc.call("execution.attention", {"task_id": card, "action": "pause_tracking"})[
        "accepted"
    ]
    with closing(connect()) as database:
        paused = open_items.get(database, item)
        assert paused is not None and paused.monitoring == "paused"
    assert "- Tracking: paused (The user paused it.)" in paths.open_items_file().read_text()


def test_stop_on_a_card_stops_its_item_until_the_user_resumes_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, _ = a_card_on_its_item(rpc, browser, fake_openai)
    rpc.call("execution.attention", {"task_id": card, "action": "stop_tracking"})
    assert "- Tracking: stopped (The user stopped it.)" in paths.open_items_file().read_text()


def _tracking(rpc: Rpc, card: str) -> str | None:
    return rpc.call("execution.get", {"task_id": card})["card"]["tracking"]


def test_a_card_says_its_items_tracking_and_resume_follows_a_paused_item_again(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    """Live 2026-11-03 Pause said "until you resume it" with no Resume anywhere: the card says
    how its item is tracked, so its keys can follow (Pause and Stop while active, Resume while
    paused or stopped)."""
    from contextlib import closing

    from atlas.store import open_items
    from atlas.store.db import connect

    card, item = a_card_on_its_item(rpc, browser, fake_openai)
    assert _tracking(rpc, card) == "active"
    rpc.call("execution.attention", {"task_id": card, "action": "pause_tracking"})
    assert _tracking(rpc, card) == "paused"

    fake_openai.reply("Nothing new yet.", when=lambda r: "The user resumed" in str(r))
    assert rpc.call("execution.attention", {"task_id": card, "action": "resume_tracking"})[
        "accepted"
    ]

    assert _tracking(rpc, card) == "active"
    # The check Resume starts is told why it runs; once it finishes it replaces the stored reason.
    until(lambda: any("The user resumed tracking it." in str(r) for r in fake_openai.requests))
    with closing(connect()) as database:
        resumed = open_items.get(database, item)
        assert resumed is not None and resumed.monitoring == "active"
    assert "- Tracking: active" in paths.open_items_file().read_text()
    with pytest.raises(RpcError, match="already"):
        rpc.call("execution.attention", {"task_id": card, "action": "resume_tracking"})


def test_a_card_whose_item_closed_has_no_tracking_to_pause_stop_or_resume(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store import open_items
    from atlas.store.db import connect

    card, item = a_card_on_its_item(rpc, browser, fake_openai)
    with closing(connect()) as database:
        current = open_items.get(database, item)
        assert current is not None
        open_items.change(
            database,
            item,
            current.revision,
            {},
            evidence="Acme accepted.",
            task_id="",
            now=time.time(),
            resolution="fulfilled",
        )

    assert _tracking(rpc, card) is None


def test_stop_bringing_these_keeps_a_rule_in_preferences(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, _ = a_card_on_its_item(rpc, browser, fake_openai)
    assert rpc.call("execution.attention", {"task_id": card, "action": "stop_bringing"})["accepted"]
    assert f'Stop bringing me cards like "{RESULT["title"]}".' in paths.memory_file().read_text()


def test_open_items_md_names_the_items_card_once_it_shows(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, item = a_card_on_its_item(rpc, browser, fake_openai)
    block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
    assert f"- Live card: {card} (result, expires " in block


def test_a_question_naming_no_item_is_refused_until_it_names_one(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from tests.api.open_item_cards import an_open_item

    ambient(rpc, browser)
    asked = {"questions": [{"question": "Start the pilot Friday?", "options": ["Yes", "No"]}]}
    fake_openai.reply(ToolCall("AskUserQuestion", asked))
    fake_openai.reply(ToolCall("AskUserQuestion", lambda _: {**asked, "open_item": an_open_item()}))
    start = len(fake_openai.requests)
    assert post(browser, body(when=time.time()), delivery="ask").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not [c for c in rpc.call("execution.list")["cards"] if c["needs_you"]]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert any("belongs to the Open item" in e for e in errors_after(fake_openai, start))


def test_a_question_after_the_run_added_its_item_belongs_to_that_item(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    asked = {"questions": [{"question": "Send Dana the pricing sheet?", "options": ["Yes", "No"]}]}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("AskUserQuestion", asked))
    assert post(browser, body(when=time.time()), delivery="ask").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not [c for c in rpc.call("execution.list")["cards"] if c["needs_you"]]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert (
        '- Decisions asked: "Send Dana the pricing sheet?"' in paths.open_items_file().read_text()
    )


def test_the_users_answer_is_kept_on_the_items_decisions_asked(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    asked = {"questions": [{"question": "Bring the review back?", "options": ["Yes", "No"]}]}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("AskUserQuestion", asked))
    assert post(browser, body(when=time.time()), delivery="ask").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (waiting := [c for c in rpc.call("execution.list")["cards"] if c["needs_you"]]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    task = waiting[0]["task"]["id"]
    question = rpc.call("task.questions", {"task_id": task})
    fake_openai.reply("Left stopped, as the user said.")
    answered = rpc.call(
        "task.answer",
        {"task_id": task, "question_id": question["question_id"], "text": "No, leave it stopped"},
    )
    assert answered["accepted"]
    assert '- Decisions asked: "Bring the review back?" (' in paths.open_items_file().read_text()
    assert "(answered: No, leave it stopped)" in paths.open_items_file().read_text()


def test_an_item_with_a_question_card_takes_no_second_card(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    asked = {"questions": [{"question": "Send Dana the pricing sheet?", "options": ["Yes", "No"]}]}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("AskUserQuestion", asked))
    assert post(browser, body(when=time.time()), delivery="ask").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (waiting := [c for c in rpc.call("execution.list")["cards"] if c["needs_you"]]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    item = added_item(fake_openai.requests[-1])

    start = len(fake_openai.requests)
    fake_openai.reply(ToolCall("PublishResultCard", {**SECOND, "open_item": item}))
    fake_openai.reply("The question still holds; recorded the news on the item instead.")
    assert post(browser, body(when=time.time() + 60), delivery="two").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not any("waits on the user's decision" in e for e in errors_after(fake_openai, start)):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert live(item) == [waiting[0]["id"]]


def test_open_items_md_follows_the_card_off_home_and_back(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, item = a_card_on_its_item(rpc, browser, fake_openai)

    def live_card() -> str:
        block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
        return next(line for line in block.splitlines() if line.startswith("- Live card: "))

    rpc.call("execution.attention", {"task_id": card, "action": "not_now"})
    assert live_card() == "- Live card: none"
    rpc.call("execution.attention", {"task_id": card, "action": "back_now"})
    assert live_card().startswith(f"- Live card: {card} ")
    rpc.call("execution.attention", {"task_id": card, "action": "dismiss"})
    assert live_card() == "- Live card: none"
    rpc.call("trail.bring_back", {"card": "atlas", "id": card})
    assert live_card().startswith(f"- Live card: {card} ")


def an_expired_question(rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI) -> tuple[str, str]:
    """A question on its item that expired unanswered: (card, item)."""
    from contextlib import closing

    from atlas.store import card_expiry
    from atlas.store.db import connect

    ambient(rpc, browser)
    asked = {"questions": [{"question": "Send Dana the pricing sheet?", "options": ["Yes", "No"]}]}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(ToolCall("AskUserQuestion", asked))
    assert post(browser, body(when=time.time()), delivery="ask").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (waiting := [c for c in rpc.call("execution.list")["cards"] if c["needs_you"]]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    item = added_item(fake_openai.requests[-1])
    with closing(connect()) as database:
        card_expiry.expire_due(database, time.time() + 3 * 86400)
    return waiting[0]["id"], item


def test_an_expired_question_stops_its_work_and_bring_back_looks_at_its_item_again(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store import tasks
    from atlas.store.db import connect

    card, item = an_expired_question(rpc, browser, fake_openai)
    assert rpc.call("execution.list")["cards"] == []
    with closing(connect()) as database:
        assert tasks.queued_count(database) == 0

    # Nothing comes back to show: Atlas looks at the item again, and the answer says so.
    assert rpc.call("trail.bring_back", {"card": "atlas", "id": card}) == {
        "accepted": True,
        "brought": "check",
    }

    block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
    next_check = next(line for line in block.splitlines() if line.startswith("- Next check: "))
    assert "The user brought back" in next_check
    assert "Send Dana the pricing sheet?" in next_check
    assert card not in [c["id"] for c in rpc.call("execution.list")["cards"]]
    assert card not in [c["id"] for c in rpc.call("trail.dismissed")["cards"]]

    fake_openai.reply("Nothing to ask now.", when=lambda r: "The user brought back" in str(r))
    deadline = time.monotonic() + HANG_GUARD
    while not any("The user brought back" in str(r) for r in fake_openai.requests):
        assert time.monotonic() < deadline, "the item's check never ran"
        time.sleep(0.1)
    with pytest.raises(RpcError, match="isn't dismissed"):
        rpc.call("trail.bring_back", {"card": "atlas", "id": card})


def test_bring_back_refuses_while_its_items_tracking_is_paused(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store import open_items
    from atlas.store.db import connect

    card, item = an_expired_question(rpc, browser, fake_openai)
    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {"monitoring": "paused", "inactive_reason": "The user paused it."},
            evidence="Paused.",
            task_id="",
            now=time.time(),
        )
    with pytest.raises(RpcError, match="paused"):
        rpc.call("trail.bring_back", {"card": "atlas", "id": card})
    assert card in [c["id"] for c in rpc.call("trail.dismissed")["cards"]]


def test_bring_back_refuses_an_expired_question_whose_item_has_a_new_card(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, item = an_expired_question(rpc, browser, fake_openai)
    fake_openai.reply(ToolCall("PublishResultCard", {**SECOND, "open_item": item}))
    wake_up(rpc, browser, "two", time.time() + 60)

    with pytest.raises(RpcError, match="already has a card"):
        rpc.call("trail.bring_back", {"card": "atlas", "id": card})
