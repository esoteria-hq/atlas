"""Atlas card work that fails, gives up, is fenced or is blocked always reaches the rep as a stuck
card, whatever its quiet choice: a plain reason, needs_you and one notice."""

import json
import time
from contextlib import closing
from typing import Any

from fastapi.testclient import TestClient

from atlas import paths
from atlas.integrations.tokens import write_private
from atlas.store import db
from tests.api.model_calls import deciding, received
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ROUTE, TEAM, ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD

type Json = dict[str, Any]


def stuck_card(rpc: Rpc) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = [card for card in rpc.call("execution.list")["cards"] if card["stuck_reason"]]
        if cards:
            [card] = cards
            return card
        assert time.monotonic() < deadline, json.dumps(rpc.call("task.list"))
        time.sleep(0.02)


def one_notice(rpc: Rpc, card: Json) -> Json:
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert (notice["execution_id"], notice["kind"]) == (card["id"], "stuck")
    return notice


def test_event_work_that_fails_is_a_stuck_card_and_try_again_takes_it_off(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.fail(400)
    assert post(browser, body()).status_code == 200
    card = stuck_card(rpc)
    assert card["task"]["status"] == "failed"
    assert card["needs_you"] is True
    assert card["stuck_fix"] == "try_again"
    assert card["stuck_reason"].startswith("Atlas couldn't finish this")
    assert one_notice(rpc, card)["heading"] == card["title"]
    fake_openai.reply("Checked again; nothing to tell.")
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"]
    again = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert (again["stuck_reason"], again["needs_you"]) == (None, False)


def test_a_blocker_never_ends_completed_and_its_words_are_the_stuck_reason(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    words = "The pilot handoff can't go ahead: the customer's security review is still open."
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot handoff is blocked",
                "text": words,
                "category": "grow",
                "reason": "The pilot can advance the account.",
                "stuck_reason": words,
                "stuck_fix": "try_again",
                "open_item": an_open_item(),
            },
        )
    )
    assert post(browser, body()).status_code == 200
    card = stuck_card(rpc)
    deadline = time.monotonic() + HANG_GUARD
    while (task := rpc.call("execution.get", {"task_id": card["id"]})["card"]["task"])[
        "status"
    ] == "running":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert (task["status"], task["wait_reason"]) == ("waiting", "blocked")
    assert (card["stuck_reason"], card["stuck_fix"], card["needs_you"]) == (
        words,
        "try_again",
        True,
    )
    assert one_notice(rpc, card)["heading"] == card["title"]


def test_work_left_with_a_blocked_checklist_item_is_stuck_naming_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(
        ToolCall(
            "TodoWrite",
            {
                "action": "update",
                "expected_revision": 0,
                "items": [
                    {
                        "id": "handoff",
                        "text": "Send the pilot handoff",
                        "status": "blocked",
                        "note": "no signed order form",
                    }
                ],
            },
        )
    )
    fake_openai.reply("Stopping here.")
    assert post(browser, body()).status_code == 200
    card = stuck_card(rpc)
    assert card["stuck_reason"] == (
        "Atlas is blocked on: Send the pilot handoff (no signed order form)."
    )
    one_notice(rpc, card)


def test_a_card_in_front_of_the_rep_that_is_fenced_is_stuck_saying_why(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    account = ambient_account(rpc, browser)
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {"question": "Which term should the pilot quote?", "options": ["1y", "3y"]}
                ],
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["needs_you"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    question = rpc.call("task.questions", {"task_id": cards[0]["id"]})
    notices = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    rpc.call("notification.ack", {"device_id": "mac", "ids": [n["id"] for n in notices]})
    # What Atlas watches changed while the card waited on the rep.
    bind(account, revision=2)
    assert rpc.call(
        "task.answer",
        {"task_id": cards[0]["id"], "question_id": question["question_id"], "text": "1y"},
    )["accepted"]
    card = stuck_card(rpc)
    assert card["task"]["status"] == "stopped"
    assert card["stuck_reason"].startswith("Atlas stopped this part way")
    one_notice(rpc, card)
    assert len(fake_openai.requests) == 1


def test_fenced_work_nobody_has_seen_leaves_no_trace(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    account = ambient_account(rpc, browser)
    hold = Hold()
    fake_openai.reply(hold, "First change quiet.")
    assert post(browser, body(), delivery="first").status_code == 200
    hold.wait_reached()
    try:
        raw = json.loads(body())
        raw["webhookTimestamp"] += 1
        assert post(browser, json.dumps(raw).encode(), delivery="queued").status_code == 200
        # The second change is held, its Wake-up queued behind the first.
        deadline = time.monotonic() + HANG_GUARD
        while not received("linear.issue", 2):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        bind(account, revision=2)
    finally:
        hold.release()
    deadline = time.monotonic() + HANG_GUARD
    while (
        deciding()
        or _unsettled("linear.issue")
        or any(task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"])
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    # The second change was fenced before any model ran: its Wake-up stopped once admitted, or,
    # when it was still waiting for the first on its thread, it never became one.
    tasks = rpc.call("task.list")["tasks"]
    assert [task["status"] for task in tasks] in (["completed"], ["completed", "stopped"])
    assert len(fake_openai.requests) == 1
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []


def _unsettled(source: str) -> bool:
    """Whether a change from `source` is neither work yet nor let go."""
    with closing(db.connect()) as database:
        return (
            database.execute(
                "SELECT 1 FROM proactive_observations WHERE source=? AND admitted=0", (source,)
            ).fetchone()
            is not None
        )


def ambient_account(rpc: Rpc, browser: TestClient) -> str:
    ambient(rpc, browser)
    return json.loads((paths.credentials_dir() / f"linear-event-{ROUTE}.json").read_text())[
        "connection_id"
    ]


def bind(account: str, *, revision: int) -> None:
    write_private(
        paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"),
        {
            "connection_id": account,
            "routine_id": "",
            "revision": revision,
            "team_id": TEAM,
            "actions": ["update"],
            "secret": "webhook-secret-long",
            "ambient": True,
        },
    )
