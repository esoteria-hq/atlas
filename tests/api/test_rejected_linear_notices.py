"""Linear's receiver answers 200 to every signed delivery, used or not, and keeps why each one it
didn't use became no work (other team, stale, a kind Atlas doesn't follow), never its content."""

import json

import pytest
from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_rejected_notices import kept
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    return clock


def test_linears_unused_answers_still_say_200_and_keep_why(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    other_team = json.loads(body(when=clock.now.timestamp()))
    other_team["data"]["teamId"] = "33333333-3333-4333-8333-333333333333"
    stale = body(when=clock.now.timestamp() - 120)
    comment = json.loads(body(when=clock.now.timestamp()))
    comment.update(type="Comment", data={"id": "c-1", "body": "Looks good", "issueId": "i-1"})

    for number, raw in enumerate(
        [json.dumps(other_team).encode(), stale, json.dumps(comment).encode()]
    ):
        answer = post(browser, raw, delivery=f"unused-{number}")
        assert (answer.status_code, answer.json()["accepted"]) == (200, False)

    kept_now = kept()
    assert [(each.reason, each.status) for each in reversed(kept_now)] == [
        ("another team's issue", 200),
        ("stale: sent over 60 seconds before it arrived", 200),
        ("a kind of change Atlas doesn't follow", 200),
    ]
    assert kept_now[0].detail == "Comment" and "Looks good" not in str(kept_now)
