"""Independent Drive resources cannot lose current source investigations."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_google_events import configured
from tests.api.test_proactive_card_recovery import finished
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import DriveFile
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def result(model: FakeOpenAI, title: str, evidence: str) -> None:
    model.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": title,
                "text": evidence,
                "category": "answer",
                "reason": "Current evidence advances the pending outcome.",
                "open_item": an_open_item("item: " + title, title),
            },
        ),
        # The Coordinator reads each change's words too (issue 05 of the 2026-11-03 verification),
        # so the result is the looking run's, never the Coordinator's.
        when=lambda request: (
            evidence in str(request.get("input")) and not is_coordinator_call(request)
        ),
    )


def test_two_selected_drive_files_each_keep_their_own_current_resource_identity(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    fake_google.answer(
        "GET", "www.googleapis.com", "/drive/v3/changes/startPageToken", {"startPageToken": "1"}
    )
    fake_google.answer(
        "GET",
        "www.googleapis.com",
        "/drive/v3/changes",
        {"newStartPageToken": "2", "changes": [{"fileId": "file-a"}, {"fileId": "file-b"}]},
    )
    fake_google.drive("rep@acme.com").add(
        DriveFile("file-a", "Proposal A", "text/plain", content=b"Proposal A is approved."),
        DriveFile("file-b", "Proposal B", "text/plain", content=b"Proposal B needs a signed PO."),
    )
    configured(rpc, browser, fake_google, fake_openai, "drive", ["file-a", "file-b"])
    result(fake_openai, "Proposal A ready", "Proposal A is approved.")
    result(fake_openai, "Proposal B ready", "Proposal B needs a signed PO.")
    wait_calls(rpc, fake_openai, 3)
    cards = rpc.call("execution.list")["cards"]
    assert {card["title"] for card in cards} == {"Proposal A ready", "Proposal B ready"}
    assert all(finished(rpc, card["id"])["task"]["status"] == "completed" for card in cards)
    assert all(task["status"] == "completed" for task in rpc.call("task.list")["tasks"])


def chat(name: str, text: str, created: str) -> dict[str, str]:
    return {"name": "spaces/deal/messages/" + name, "text": text, "createTime": created}


def answer_chat(
    google: FakeGoogle, *messages: dict[str, str], more: bool = False, cursor: str = ""
) -> None:
    google.answer_page(
        "GET",
        "chat.googleapis.com",
        "/v1/spaces/deal/messages",
        cursor,
        {"messages": list(messages), **({"nextPageToken": "more"} if more else {})},
    )
    for message in messages:
        google.answer("GET", "chat.googleapis.com", "/v1/" + message["name"], dict(message))


def chat_state(rpc: Rpc) -> str:
    return next(row for row in rpc.call("source.list")["connections"] if row["product"] == "Chat")[
        "state"
    ]


def wait_until(predicate: Any) -> None:
    import time

    deadline = time.monotonic() + HANG_GUARD
    while not predicate():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def read_message(google: FakeGoogle, name: str) -> bool:
    return any(
        call.url.path == "/v1/spaces/deal/messages/" + name
        for call in google.calls("chat.googleapis.com")
    )
