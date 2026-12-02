"""An edit Atlas makes on its own runs once Auto Review allows it, the reviewer told Atlas started
the work (`docs/adr/2026-11-01-atlas-own-actions-go-through-auto-review.md`)."""

import json
import time

from fastapi.testclient import TestClient

from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import Linear
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import reviewed
from tests.waits import HANG_GUARD


def test_an_unasked_issue_edit_runs_once_auto_review_allows_it_told_atlas_started_it(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, linear: Linear
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][0]["id"]
    issue = "22222222-2222-4222-8222-222222222222"
    arguments = {
        "connection": account,
        "request_id": "suggested-date",
        "id": issue,
        "fields": {"dueDate": "2026-10-20"},
    }
    fake_openai.reply(ToolCall("EditLinearIssue", arguments))
    fake_openai.reply("The suggested date is set.")
    assert post(browser, body()).status_code == 200
    wait_calls(rpc, fake_openai, 2)
    deadline = time.monotonic() + HANG_GUARD
    while not (
        mutations := [
            json.loads(request.content)
            for request in linear.requests
            if request.url.path == "/graphql"
            and json.loads(request.content).get("query", "").startswith("mutation")
        ]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert mutations[0]["variables"]["input"] == {"dueDate": "2026-10-20"}
    assert rpc.call("approval.list")["cards"] == []
    [asked] = reviewed(fake_openai)
    assert "Atlas started this work itself" in json.dumps(asked)
