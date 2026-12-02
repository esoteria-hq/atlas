"Signed Linear events admit only the accepted profile routine and deduplicate replay."

import hashlib
import hmac
import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.integrations.tokens import write_private
from tests.api.open_item_cards import an_open_item, on_its_item
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import connect
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.waits import HANG_GUARD

ROUTE = "a" * 32
TEAM = "11111111-1111-4111-8111-111111111111"


def ambient(rpc: Rpc, browser: TestClient) -> None:
    account = connect(rpc, browser)
    write_private(
        paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"),
        {
            "connection_id": account,
            "routine_id": "",
            "revision": 1,
            "team_id": TEAM,
            "actions": ["update"],
            "secret": "webhook-secret-long",
            "ambient": True,
        },
    )


def upload_pricing(
    rpc: Rpc, task: dict[str, Any], question: dict[str, Any], content: bytes
) -> dict[str, Any]:
    import base64

    upload = rpc.call(
        "message_file.start",
        {
            "session_id": task["session_id"],
            "task_id": task["id"],
            "question_id": question["question_id"],
            "name": "pricing.txt",
            "media_type": "text/plain",
            "size": len(content),
        },
    )
    rpc.call(
        "message_file.write",
        {"file_id": upload["file_id"], "offset": 0, "data": base64.b64encode(content).decode()},
    )
    rpc.call(
        "message_file.finish",
        {"file_id": upload["file_id"], "sha256": hashlib.sha256(content).hexdigest()},
    )
    return upload


def setup(rpc: Rpc, browser: TestClient, isolated_home: Path) -> dict[str, object]:
    account = connect(rpc, browser)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Issue review",
            "instruction": "Read the changed issue and report requested customer follow-ups",
            "trigger": {
                "kind": "event",
                "source": "linear.issue",
                "connection_id": account,
                "resource": TEAM,
                "event_kinds": ["update"],
            },
        },
    )["routine"]
    write_private(
        paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"),
        {
            "connection_id": account,
            "routine_id": routine["id"],
            "revision": routine["revision"],
            "team_id": TEAM,
            "actions": ["update"],
            "secret": "webhook-secret-long",
        },
    )
    return routine


def body(organization: str = "org-one", when: float | None = None) -> bytes:
    return json.dumps(
        {
            "organizationId": organization,
            "webhookTimestamp": int((when or time.time()) * 1000),
            "type": "Issue",
            "action": "update",
            "data": {"id": "22222222-2222-4222-8222-222222222222", "teamId": TEAM},
        }
    ).encode()


def post(browser: TestClient, raw: bytes, *, delivery: str = "one", signature: str | None = None):
    return browser.post(
        "/events/linear/" + ROUTE,
        content=raw,
        headers={
            "Authorization": "",
            "Linear-Delivery": delivery,
            "Linear-Signature": signature
            or hmac.new(b"webhook-secret-long", raw, hashlib.sha256).hexdigest(),
        },
    )


def test_linear_hears_200_for_every_signed_delivery_atlas_receives(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    setup(rpc, browser, isolated_home)
    comment = json.loads(body())
    comment.update(type="Comment", data={"id": "c-1", "body": "Looks good", "issueId": "i-1"})
    other_team = json.loads(body())
    other_team["data"]["teamId"] = "33333333-3333-4333-8333-333333333333"
    for number, event in enumerate([comment, other_team]):
        answer = post(browser, json.dumps(event).encode(), delivery=f"unused-{number}")
        assert answer.status_code == 200
        assert answer.json() == {"accepted": False, "duplicate": False}
    fake_openai.reply("Issue checked.")
    assert post(browser, body(), delivery="used").status_code == 200
    assert post(browser, body(), signature="bad").status_code == 401


def test_verified_receipt_runs_once_and_bad_or_stale_events_never_run(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    routine = setup(rpc, browser, isolated_home)
    assert post(browser, body(), signature="bad").status_code == 401
    # Signed but stale, or from another organization: received with 200 and never run.
    for unused in (body(when=time.time() - 1000), body("another-org")):
        answer = post(browser, unused, delivery="unused")
        assert answer.status_code == 200 and answer.json()["accepted"] is False
    hold = Hold()
    fake_openai.reply(hold, "Issue checked.")
    raw = body()
    assert post(browser, raw).status_code == 200
    hold.wait_reached()
    assert post(browser, raw, delivery="changed-unsigned-header").json()["duplicate"] is True
    hold.release()
    deadline = time.monotonic() + HANG_GUARD
    runs: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        runs = rpc.call("routine.list")["routines"][0]["runs"]
        if runs and runs[0]["status"] == "completed":
            break
        time.sleep(0.02)
    assert len(runs) == 1
    assert runs[0]["result"] == "Issue checked."
    assert "current_issue" in str(fake_openai.requests[0])
    rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
    assert post(browser, body(), delivery="new").status_code == 200
    assert len(rpc.call("routine.list")["routines"][0]["runs"]) == 1


@pytest.mark.parametrize("is_ambient", [False, True])
def test_unhandled_verified_receipt_survives_api_restart(
    linear: Any, fake_openai: FakeOpenAI, isolated_home: Path, is_ambient: bool
) -> None:
    import httpx

    from atlas.api.app import create_app
    from atlas.integrations.linear import linear_app
    from atlas.integrations.providers import Provider, Providers
    from tests.api.rep_client import rep_client

    def application():
        return create_app(
            openai=fake_openai.client(),
            providers=Providers(
                Provider(
                    linear_app("client", "secret"),
                    httpx.AsyncClient(transport=httpx.MockTransport(linear.answer)),
                )
            ),
            learn_your_voice=False,
        )

    with rep_client(application()) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        ambient(rpc, browser) if is_ambient else setup(rpc, browser, isolated_home)
        linear.error = True
        assert post(browser, body()).status_code == 200
    linear.error = False
    time.sleep(6)
    fake_openai.reply("Recovered issue checked.")
    with rep_client(application()) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        runs: list[dict[str, Any]] = []
        deadline = time.monotonic() + HANG_GUARD
        while time.monotonic() < deadline:
            if is_ambient:
                runs = rpc.call("task.list")["tasks"]
            else:
                runs = rpc.call("routine.list")["routines"][0]["runs"]
            if runs and runs[0]["status"] == "completed":
                break
            time.sleep(0.02)
        assert len(runs) == 1
        assert runs[0]["result"] == ("" if is_ambient else "Recovered issue checked.")
        if is_ambient:
            assert rpc.call("execution.list")["cards"] == []


def test_removed_connection_forgets_signing_binding_and_never_runs(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    setup(rpc, browser, isolated_home)
    account = rpc.call("connection.list")["connections"][0]["id"]
    rpc.call("connection.remove", {"connection_id": account})
    assert not (paths.credentials_dir() / ("linear-event-" + ROUTE + ".json")).exists()
    assert post(browser, body()).status_code == 404
    assert rpc.call("routine.list")["routines"][0]["runs"] == []
    assert not fake_openai.requests


def test_removal_only_routine_is_refused_before_acceptance(rpc: Rpc, browser: TestClient) -> None:
    import pytest

    from tests.api.rpc import RpcError

    account = connect(rpc, browser)
    with pytest.raises(RpcError, match="supported issue event kinds"):
        rpc.call(
            "routine.save",
            {
                "name": "Removed issue",
                "instruction": "Read removed issue",
                "trigger": {
                    "kind": "event",
                    "source": "linear.issue",
                    "connection_id": account,
                    "resource": TEAM,
                    "event_kinds": ["remove"],
                },
            },
        )


def test_ambient_issue_event_uses_atlas_and_a_card_without_inventing_a_routine(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, isolated_home: Path
) -> None:
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    routines_before = rpc.call("routine.list")["routines"]
    write_private(
        paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"),
        {
            "connection_id": account,
            "routine_id": "",
            "revision": 1,
            "team_id": TEAM,
            "actions": ["update"],
            "secret": "webhook-secret-long",
            "ambient": True,
        },
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "linear:pilot",
                    "text": "Pilot requested for Friday; prepare the customer handoff.",
                    "done_when": "Customer has accepted the pilot handoff.",
                    "next": "Prepare the handoff from the issue and meeting context.",
                    "waiting_on": "user",
                    "check_at": time.time() + 86400,
                    "evidence": "Linear ENG-42 current description: Ship Friday.",
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            on_its_item(
                {
                    "title": "Pilot handoff needs a date",
                    "text": (
                        "The pilot is requested for Friday. I can prepare the handoff once the "
                        "meeting date is confirmed."
                    ),
                    "category": "grow",
                    "reason": (
                        "A successful pilot can advance the customer relationship; "
                        "no revenue is verified."
                    ),
                }
            ),
        )
    )
    raw = body()
    assert post(browser, raw).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["task"]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = cards[0]
    assert card["routine_id"] is None
    assert card["origin"]["kind"] == "event"
    assert card["category"] == "grow"
    assert card["communication"] == (
        "The pilot is requested for Friday. I can prepare the handoff once the "
        "meeting date is confirmed."
    )
    assert rpc.call("routine.list")["routines"] == routines_before
    assert rpc.call("session.list")["sessions"] == []
    request = str(fake_openai.requests[0])
    assert "current_issue" in request and "Ship Friday" in request
    assert "GetDynamicTools" in request
    assert post(browser, raw, delivery="replay").json()["duplicate"]


def test_ambient_issue_can_investigate_another_permitted_source(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_tavily: FakeTavily,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.integrations.tavily import Found
    from tests.fakes.fake_openai import ToolCall

    ambient(rpc, browser)
    monkeypatch.setenv("TAVILY_API_KEY", KEY)
    fake_tavily.found(
        "Acme pilot requirements",
        Found("Acme pilot", "https://acme.com/pilot", "Pilot requirements need a security review."),
    )
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme pilot requirements"}))
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot security requirements",
                "text": (
                    "The pilot needs security review, backed by the customer's public requirements."
                ),
                "category": "grow",
                "reason": (
                    "Security review is a step toward a successful pilot, not realized revenue."
                ),
                "open_item": an_open_item(),
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not fake_tavily.requests:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert fake_tavily.requests[0].body["query"] == "Acme pilot requirements"
    while not rpc.call("execution.list")["cards"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "security review" in rpc.call("execution.list")["cards"][0]["communication"]


def test_ambient_question_stays_on_its_card_and_resumes_from_a_versioned_answer(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    ambient(rpc, browser)
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {"question": "Which pilot date should I use?", "options": ["Friday", "Monday"]}
                ],
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["task"]["status"] == "waiting":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    task_id = cards[0]["id"]
    assert cards[0]["title"] == "Which pilot date should I use?"
    question = rpc.call("task.questions", {"task_id": task_id})
    assert not rpc.call(
        "task.answer", {"task_id": task_id, "question_id": "old-version", "text": "Monday"}
    )["accepted"]
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot plan prepared",
                "text": "The pilot plan uses Friday and is ready for your review.",
                "category": "grow",
                "reason": "A supported next step toward a successful pilot.",
                "open_item": an_open_item(),
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {"task_id": task_id, "question_id": question["question_id"], "text": "Friday"},
    )["accepted"]
    while True:
        card = rpc.call("execution.get", {"task_id": task_id})["card"]
        if card["task"]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert card["answers"][0]["answer"] == "Friday"
    assert card["id"] == task_id
    assert rpc.call("session.list")["sessions"] == []


def test_connection_health_reports_retained_failed_event_receipts(
    rpc: Rpc, browser: TestClient, isolated_home: Path, linear: Any
) -> None:
    setup(rpc, browser, isolated_home)
    linear.error = True
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while True:
        sources = rpc.call("source.list")["connections"]
        if sources and sources[0]["state"] == "interrupted":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert sources[0]["pending"] == 1
    assert sources[0]["last_observed_at"] is not None
    assert "pending" in sources[0]["reason"].lower()


def test_ordinary_event_text_remains_private_in_public_task_reads(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply("PRIVATE: internal bookkeeping, nothing useful changed.")
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while True:
        tasks = rpc.call("task.list")["tasks"]
        completed = [task for task in tasks if task["status"] == "completed"]
        if completed:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    from atlas.api.contracts.tasks import TaskView

    assert TaskView.model_validate(completed[-1]).checkpoint == ""
    assert completed[-1]["result"] == ""
    assert rpc.call("execution.list")["cards"] == []
    card = rpc.call("execution.get", {"task_id": completed[-1]["id"]})["card"]
    assert card["communication"] is None
    assert card["task"]["result"] == ""


def test_card_owned_upload_resumes_only_the_waiting_question(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    ambient(rpc, browser)
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "Can you provide the pilot pricing file?",
                        "options": ["Upload pricing", "Use another source"],
                    }
                ],
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["task"]["status"] == "waiting":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    task = cards[0]["task"]
    question = rpc.call("task.questions", {"task_id": task["id"]})
    content = b"Pilot pricing: 12 seats at USD 100 per month."
    upload = upload_pricing(rpc, task, question, content)
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": upload["file_id"]}))
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot proposal prepared",
                "text": "The pilot proposal uses the supplied pricing and is ready for review.",
                "category": "grow",
                "reason": "A supported proposal can advance the customer conversation.",
                "open_item": an_open_item(),
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {
            "task_id": task["id"],
            "question_id": question["question_id"],
            "text": "Use this pricing file.",
            "file_ids": [upload["file_id"]],
        },
    )["accepted"]
    while True:
        card = rpc.call("execution.get", {"task_id": task["id"]})["card"]
        if card["task"]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "12 seats at USD 100 per month" in str(fake_openai.requests[-1]["input"])
    assert card["answers"][0]["files"][0]["name"] == "pricing.txt"
    assert rpc.call("session.list")["sessions"] == []

    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": upload["file_id"]}))
    fake_openai.reply("The supplied price is USD 100 per seat per month.")
    followup = rpc.call(
        "execution.ask", {"task_id": task["id"], "text": "Recheck the supplied pricing."}
    )
    deadline = time.monotonic() + HANG_GUARD
    while (
        next(
            t
            for t in rpc.call("task.list", {"session_id": followup["session_id"]})["tasks"]
            if t["id"] == followup["task_id"]
        )["status"]
        != "completed"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "12 seats at USD 100 per month" in str(fake_openai.requests[-1]["input"])

    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": upload["file_id"]}))
    fake_openai.reply("That input belongs to another card.")
    unrelated = rpc.call("session.create")["session_id"]
    rpc.submit(unrelated, "Try to read this file from a separate chat.")
    outputs = [
        part.get("output", "")
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert "belongs to this chat or card" in str(outputs)
    assert "12 seats at USD 100" not in str(outputs)


def test_card_discussion_keeps_task_progress_private_while_retaining_requested_answer(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    from tests.fakes.fake_openai import ToolCall

    ambient(rpc, browser)
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Proposal ready",
                "text": "The proposal is ready to review.",
                "category": "grow",
                "reason": "A proposal can advance the customer conversation.",
                "open_item": an_open_item(),
            },
        )
    )
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    fake_openai.reply("Requested clarification: the proposal covers 12 seats.")
    followup = rpc.call("execution.ask", {"task_id": cards[0]["id"], "text": "How many seats?"})
    deadline = time.monotonic() + HANG_GUARD
    while True:
        task = rpc.call("task.list", {"task_id": followup["task_id"]})["tasks"][0]
        if task["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert task["result"] == ""
    card = rpc.call("execution.get", {"task_id": cards[0]["id"]})["card"]
    assert card["followups"][0]["result"] == ""
    assert "Requested clarification: the proposal covers 12 seats." in str(card["discussion"])
    assert rpc.call("session.list")["sessions"] == []


def test_monitoring_health_does_not_claim_old_receipts_are_a_current_binding(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
) -> None:
    ambient(rpc, browser)
    fake_openai.reply("No useful change.")
    assert post(browser, body()).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        source["state"] == "monitoring" for source in rpc.call("source.list")["connections"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    (paths.credentials_dir() / ("linear-event-" + ROUTE + ".json")).unlink()
    source = next(
        entry for entry in rpc.call("source.list")["connections"] if entry["provider"] == "linear"
    )
    assert source["state"] == "needs_setup"
    assert source["last_observed_at"] is not None
    assert "binding" in source["reason"].lower()
