"""The user's Send on a card of Atlas's own work resumes that work only once no other run is at
work on its Open item: pressed while a later Wake-up works the same item, the resumed run waits for
it at pickup, then carries on after it (docs/adr/2026-11-15-one-run-per-open-item.md)."""

import json
import time
from contextlib import closing

from fastapi.testclient import TestClient

from atlas.store import open_items
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.rpc import Json, Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_news_joins_a_card import OTHER_ISSUE, another_issue
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import quiet_for, until

CONFIRMING = "Confirming Friday for the pilot."
LATER = "The later change is read."


def an_item_citing(account: str, issue: str) -> str:
    """The pilot's Open item, citing the Linear issue `issue` (not the one the first change is
    on), by id."""
    with closing(connect()) as database:
        return open_items.add(
            database,
            {
                "goal_key": "linear:pilot-handoff",
                "text": "Confirm Friday for the pilot.",
                "done_when": "The customer has confirmed Friday.",
                "next": "Confirm Friday on the issue.",
                "waiting_on": "user",
                "check_at": 4102444800,
                "source_refs": [
                    {"source": "linear.issue", "connection_id": account, "resource": issue}
                ],
            },
            evidence="The customer wants the pilot on Friday.",
            task_id="",
            now=time.time(),
        ).id


def resumed(request: Json) -> bool:
    """A request of the work carrying on once the user's Send went."""
    return "comment-confirming" in json.dumps(request.get("input"))


def test_send_pressed_while_a_wake_up_works_the_item_resumes_its_work_after_that_run(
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
    later = Hold()
    fake_openai.reply(later, LATER)

    assert post(browser, another_issue(time.time() + 60), delivery="two").status_code == 200
    later.wait_reached()
    try:
        before = len(fake_openai.requests)
        fake_openai.reply("Friday is confirmed.", when=resumed)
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

    until(lambda: any(resumed(request) for request in fake_openai.requests[before:]))
