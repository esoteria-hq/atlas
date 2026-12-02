"""A newer verified source change requires a fresh draft before an old review can send."""

import json
import time
import uuid
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.linear import linear_app
from atlas.integrations.providers import Provider, Providers
from atlas.store import observations, tasks
from atlas.store.db import connect
from tests.api.conftest import Waits
from tests.api.open_item_cards import an_open_item
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_proactive_card_recovery import application, waiting_card
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_approvals import updates_until_settled
from tests.api.test_ws_linear import Linear
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD, quiet_for


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds each invitation and comment here on its card, which these tests read
    (`test_ws_sends_now.py`: one the user asked for goes after review)."""
    hold_what_reaches_people(fake_openai)


def pilot_result() -> ToolCall:
    return ToolCall(
        "PublishResultCard",
        {
            "title": "Pilot inspected",
            "text": "Friday remains planned.",
            "category": "answer",
            "reason": "The rep tracks the pilot.",
            # Each run's card on its own item: an item has one card.
            "open_item": an_open_item("pilot-" + uuid.uuid4().hex[:8], "Plan the pilot."),
        },
    )


@pytest.fixture
def read_holds() -> dict[int, Hold]:
    return {}


@pytest.fixture
def client(
    linear: Linear, fake_openai: FakeOpenAI, waits: Waits, read_holds: dict[int, Hold]
) -> Iterator[TestClient]:
    now = datetime.now(UTC)
    reads = 0

    async def answer(request: httpx.Request) -> httpx.Response:
        nonlocal reads
        response = linear.answer(request)
        if request.url.path != "/oauth/token" and "AtlasIssue(" in request.content.decode():
            reads += 1
            if hold := read_holds.get(reads):
                await hold.reach()
        return response

    async def wait(seconds: float) -> None:
        waits.append(seconds)
        if waits.hold:
            await waits.hold.reach()

    with rep_client(
        create_app(
            openai=fake_openai.client(),
            clock=lambda: now,
            providers=Providers(
                Provider(
                    linear_app("client", "secret"),
                    httpx.AsyncClient(transport=httpx.MockTransport(answer)),
                ),
                wait=wait,
            ),
            learn_your_voice=False,
        )
    ) as browser:
        yield browser


def _status(task_id: str) -> str | None:
    with closing(connect()) as database:
        task = tasks.find(database, task_id)
    return task.status if task else None


@pytest.mark.parametrize("moment", ["model", "ReadRetainedSource"])
def test_change_during_preparation_fences_late_review_and_allows_fresh_recheck(
    rpc: Rpc,
    browser: TestClient,
    linear: Linear,
    fake_openai: FakeOpenAI,
    read_holds: dict[int, Hold],
    moment: str,
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    preparing, cancellation = Hold(), Hold()
    if moment == "model":
        fake_openai.reply(preparing, comment(account, "Confirming Friday for the pilot."))
    else:
        read_holds[2] = preparing
    assert post(browser, body()).status_code == 200
    preparing.wait_reached()
    linear.description = "The pilot was cancelled. Do not confirm Friday."
    assert post(browser, body(when=time.time() + 0.1), delivery="cancelled").status_code == 200
    try:
        deadline = time.monotonic() + HANG_GUARD
        while True:
            with closing(connect()) as database:
                changes = observations.kept(
                    database, sources=("linear.issue",), words="The pilot was cancelled"
                )
            if changes and changes[0].task_id:
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        # The change is admitted at once and its work waits at pickup while the preparation on
        # its issue runs (docs/adr/2026-11-15-one-run-per-open-item.md).
        late = str(changes[0].task_id)
        assert quiet_for(0.5, lambda: _status(late) != "ready"), _status(late)
        if moment == "ReadRetainedSource":
            fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
        fake_openai.reply("The confirmation waits for review.")
        fake_openai.reply(cancellation, "The pilot was cancelled.")
        preparing.release()
        cancellation.wait_reached()
        _owner, draft = reviewing(rpc)
        with pytest.raises(RpcError, match="changed|fresh|source"):
            rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
        assert not any(b"commentCreate" in request.content for request in linear.requests)
        fake_openai.reply(comment(account, "Acknowledging the pilot cancellation."))
        fake_openai.reply("The current cancellation reply waits for review.")
        rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "dismiss"})
        assert updates_until_settled(rpc)[-1]["status"] == "dismissed"
        # The card's work carries on only once the change's run on its issue ends.
        assert quiet_for(0.5, lambda: rpc.call("approval.list")["cards"])
        cancellation.release()
        _owner, fresh = reviewing(rpc)
        assert fresh["id"] != draft["id"]
        fake_openai.reply("The current cancellation was acknowledged.")
        rpc.call("approval.decide", {"approval_id": fresh["id"], "decision": "approve"})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
    finally:
        preparing.release()
        cancellation.release()


def test_selected_workflows_owner_discussion_keeps_its_source_fence(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply("The source is verified; no action is needed.")
    assert post(browser, body(when=time.time() - 1), delivery="warmup").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not fake_openai.requests or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    for name in ("Pilot review", "Pilot preparation"):
        rpc.call(
            "routine.save",
            {
                "name": name,
                "instruction": "Read the changed pilot issue and prepare its next steps.",
                "trigger": {"kind": "event", "source": "linear.issue", "connection_id": account},
            },
        )
    assert post(browser, body()).status_code == 200
    owner = waiting_card(rpc)
    question = rpc.call("task.questions", {"task_id": owner["id"]})
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot inspected",
                "text": "The pilot issue is read; Friday remains planned.",
                "category": "answer",
                "reason": "The rep tracks the pilot date.",
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {
            "task_id": owner["id"],
            "question_id": question["question_id"],
            "text": question["questions"][0]["options"][0],
        },
    )["accepted"]
    deadline = time.monotonic() + HANG_GUARD
    while rpc.call("execution.get", {"task_id": owner["id"]})["card"]["communication"] is None:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The confirmation waits for review.")
    rpc.call("execution.ask", {"task_id": owner["id"], "text": "Confirm Friday on the issue."})
    _owner, draft = reviewing(rpc, owner["id"])
    linear.description = "The pilot was cancelled."
    assert post(browser, body(when=time.time() + 0.1), delivery="cancelled").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while len(rpc.call("execution.list")["cards"]) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    with pytest.raises(RpcError, match="changed|fresh|source"):
        rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    assert not any(b"commentCreate" in request.content for request in linear.requests)


def test_followup_source_snapshot_survives_restart_and_new_request_gets_current_evidence(
    linear: Linear, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(pilot_result())
    with (
        rep_client(application(fake_openai, linear)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        ambient(rpc, browser)
        account = rpc.call("connection.list")["connections"][-1]["id"]
        assert post(browser, body()).status_code == 200
        deadline = time.monotonic() + HANG_GUARD
        while (
            not (cards := rpc.call("execution.list")["cards"])
            or cards[0]["task"]["status"] != "completed"
        ):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        owner = cards[0]
        fake_openai.reply(
            ToolCall(
                "AskUserQuestion",
                {
                    "questions": [
                        {
                            "question": "Which date should the issue confirmation use?",
                            "options": ["Friday", "Monday"],
                        }
                    ]
                },
            )
        )
        followup = rpc.call(
            "execution.ask",
            {"task_id": owner["id"], "text": "Confirm the pilot date on the issue."},
        )
        deadline = time.monotonic() + HANG_GUARD
        while not (question := rpc.call("task.questions", {"task_id": followup["task_id"]}))[
            "questions"
        ]:
            assert time.monotonic() < deadline
            time.sleep(0.02)
        fake_openai.reply("The cancellation needs no action.")
        linear.description = "The pilot was cancelled."
        assert post(browser, body(when=time.time() + 0.1), delivery="cancelled").status_code == 200
        deadline = time.monotonic() + HANG_GUARD
        while len(fake_openai.requests) < 3 or any(
            task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
        ):
            assert time.monotonic() < deadline
            time.sleep(0.02)
    with (
        rep_client(application(fake_openai, linear)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
        fake_openai.reply("The old confirmation waits for review.")
        assert rpc.call(
            "task.answer",
            {
                "task_id": followup["task_id"],
                "question_id": question["question_id"],
                "text": "Friday",
            },
        )["accepted"]
        _owner, stale = reviewing(rpc, owner["id"])
        with pytest.raises(RpcError, match="changed|fresh|source"):
            rpc.call("approval.decide", {"approval_id": stale["id"], "decision": "approve"})
        fake_openai.reply("The obsolete confirmation was withdrawn.")
        rpc.call("approval.decide", {"approval_id": stale["id"], "decision": "dismiss"})
        assert updates_until_settled(rpc)[-1]["status"] == "dismissed"
        deadline = time.monotonic() + HANG_GUARD
        while (
            rpc.call("task.list", {"task_id": followup["task_id"]})["tasks"][0]["status"]
            != "completed"
        ):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        fake_openai.reply(comment(account, "Acknowledging the pilot cancellation."))
        fake_openai.reply("The current acknowledgement waits for review.")
        rpc.call(
            "execution.ask",
            {
                "task_id": owner["id"],
                "text": "Acknowledge the current pilot cancellation on the issue.",
            },
        )
        _owner, fresh = reviewing(rpc, owner["id"])
        fake_openai.reply("The cancellation was acknowledged.")
        rpc.call("approval.decide", {"approval_id": fresh["id"], "decision": "approve"})
        assert updates_until_settled(rpc)[-1]["status"] == "sent"
        assert sum(b"commentCreate" in request.content for request in linear.requests) == 1


def test_newer_verified_issue_change_fences_its_prepared_comment(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The Friday confirmation waits for review.")
    assert post(browser, body()).status_code == 200
    _owner, draft = reviewing(rpc)

    linear.description = "The pilot was cancelled. Do not confirm Friday."
    investigation = Hold()
    fake_openai.reply(investigation, "The cancellation needs no outbound confirmation.")
    assert post(browser, body(when=time.time() + 0.1), delivery="cancellation").status_code == 200
    try:
        investigation.wait_reached()
        with pytest.raises(RpcError, match="changed|fresh|source"):
            rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
        assert not any(b"commentCreate" in request.content for request in linear.requests)
    finally:
        investigation.release()


@pytest.mark.parametrize("unrelated", [False, True])
def test_duplicate_or_unrelated_observations_do_not_withdraw_a_current_review(
    rpc: Rpc, browser: TestClient, linear: Linear, fake_openai: FakeOpenAI, unrelated: bool
) -> None:
    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The Friday confirmation waits for review.")
    original = body()
    assert post(browser, original).status_code == 200
    _owner, draft = reviewing(rpc)
    if unrelated:
        notice = json.loads(body(when=time.time() + 0.1))
        notice["data"]["id"] = "33333333-3333-4333-8333-333333333333"
        fake_openai.reply("The other issue needs no action.")
        assert post(browser, json.dumps(notice).encode(), delivery="other").status_code == 200
    else:
        response = post(browser, original, delivery="retry")
        assert response.status_code == 200 and response.json()["duplicate"] is True
    fake_openai.reply("The confirmation was sent.")
    accepted = rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    assert accepted["card"]["status"] == "sending"
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert sum(b"commentCreate" in request.content for request in linear.requests) == 1
