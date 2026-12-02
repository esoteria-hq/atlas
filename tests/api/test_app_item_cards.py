"""An Atlas card's about line names the app item its work came from, as the app sent it."""

import time

from fastapi.testclient import TestClient

from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def test_a_card_from_a_linear_event_is_about_its_issue(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    item = an_open_item()
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot issue moved to In Progress",
                "text": "The pilot work started; the handoff date still needs a decision.",
                "category": "grow",
                "reason": "The pilot advances the account.",
                "open_item": item,
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["communication"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert cards[0]["about"] == {
        "routine": None,
        "item": {
            "app": "Linear",
            "title": "ENG-42 · Pilot",
            "state": "In Progress",
            "people": [],
            "link": "https://linear.app/acme/issue/ENG-42/pilot",
            "ref": "ENG-42",
        },
    }
