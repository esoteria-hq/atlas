"""Approval cards carry their owning work's urgency on the wire."""

from contextlib import closing

from fastapi.testclient import TestClient

from atlas import config
from atlas.store import execution_cards, open_items
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import hold_what_reaches_people


def test_approval_list_includes_owner_urgency_from_deadline(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    hold_what_reaches_people(fake_openai)
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot comment waits for your review.")
    assert post(browser, body()).status_code == 200
    card, draft = reviewing(rpc)

    now = clock().timestamp()
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "pilot-deadline",
                "text": "Confirm Friday pilot",
                "done_when": "Comment posted",
                "next": "Post comment",
                "waiting_on": "user",
                "deadline": now + 2 * 3600,
            },
            evidence="Linear issue",
            task_id=card["id"],
            now=now,
        )
        execution_cards.belong(database, card["id"], item.id)

    listed = rpc.call("approval.list")["cards"]
    shown = next(each for each in listed if each["id"] == draft["id"])
    assert shown["urgency"] == "now"
