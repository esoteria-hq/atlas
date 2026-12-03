"""Busy and slow providers: Atlas waits as asked (or on a ladder that crosses a minute) and tries
again, gives up in plain words, says so when a provider never answers, and Stop works while a
request is slow. Waits are recorded, never slept."""

import base64
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import Waits
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_results import result_item
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OneDriveFile, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_data import Mail

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

GMAIL = "rowan@example.com"
OUTLOOK = "rowan@contoso.com"


def search_email(fake_openai: FakeOpenAI, rpc: Rpc) -> Json:
    fake_openai.reply(ToolCall("SearchEmailThreads", {"words": "contract"}, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Find the contract")
    item = result_item(fake_openai, "call-1")
    return json.loads(item["output"])


@pytest.fixture
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    fake_google.mailbox(GMAIL).add(Mail("t1", "Priya <priya@acme.com>", "Contract", text="Hi"))


@pytest.mark.usefixtures("gmail")
def test_gmails_quota_error_is_waited_out_on_a_ladder_that_crosses_a_minute(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, waits: list[float]
) -> None:
    fake_google.busy_gmail(GMAIL, times=4)

    result = search_email(fake_openai, rpc)

    assert waits == [2, 10, 30, 65]
    assert [thread["thread_id"] for thread in result["threads"]] == ["t1"]


@pytest.mark.usefixtures("gmail")
def test_retry_after_is_honoured(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, waits: list[float]
) -> None:
    fake_google.busy_gmail(GMAIL, times=1, retry_after=7)

    result = search_email(fake_openai, rpc)

    assert waits == [7]
    assert result["threads"]


@pytest.mark.usefixtures("gmail")
def test_a_provider_still_busy_after_the_ladder_is_given_up_on_in_plain_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, waits: list[float]
) -> None:
    fake_google.busy_gmail(GMAIL, times=10)

    result = search_email(fake_openai, rpc)

    assert len(waits) == 4
    assert result == {
        "error": "Google says Atlas is asking too often. Atlas waited and tried again; try again"
        " in a minute."
    }


@pytest.mark.usefixtures("gmail")
def test_a_wait_longer_than_atlas_will_wait_is_given_up_on_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, waits: list[float]
) -> None:
    fake_google.busy_gmail(GMAIL, times=1, retry_after=600)

    result = search_email(fake_openai, rpc)

    assert waits == []
    assert result == {
        "error": "Google says Atlas is asking too often. Try again in about 10 minutes."
    }


@pytest.mark.parametrize("status", [429, 503])
def test_graph_throttling_is_waited_out_too(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    waits: list[float],
    status: int,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_microsoft.mailbox(OUTLOOK).add(OutlookMail("m1", "c1", "Raj <raj@acme.com>", "Contract"))
    fake_microsoft.throttle(2, status=status, retry_after=3)

    result = search_email(fake_openai, rpc)

    assert waits == [3, 3]
    assert [thread["thread_id"] for thread in result["threads"]] == ["c1"]


@pytest.mark.usefixtures("gmail")
def test_a_provider_that_never_answers_is_named_plainly(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.time_out_gmail(GMAIL)

    result = search_email(fake_openai, rpc)

    assert result == {"error": "Google didn't answer."}


@pytest.mark.usefixtures("gmail")
def test_stop_while_a_request_is_slow_ends_the_run_and_nothing_starts_after(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    hold = Hold()
    fake_google.slow_gmail(hold)
    fake_openai.reply(
        ToolCall("SearchEmailThreads", {"words": "contract"}, call_id="call-1"),
        ToolCall("SearchEmailThreads", {"words": "renewal"}, call_id="call-2"),
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Find both"})
    assert rpc.session_event(session_id)["type"] == "tool.start"
    hold.wait_reached()

    stopped = rpc.call("session.interrupt", {"session_id": session_id})
    hold.release()
    events = rpc.events_until_complete()

    assert stopped == {"status": "interrupted"}
    assert events[-1]["payload"]["status"] == "interrupted"
    assert fake_google.searches(GMAIL) == ["contract"]


@pytest.mark.usefixtures("gmail")
def test_stop_while_atlas_waits_on_a_busy_provider_ends_the_run_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, waits: Waits
) -> None:
    waits.hold = Hold()
    fake_google.busy_gmail(GMAIL, times=1, retry_after=30)
    fake_openai.reply(
        ToolCall("SearchEmailThreads", {"words": "contract"}, call_id="call-1"),
        ToolCall("SearchEmailThreads", {"words": "renewal"}, call_id="call-2"),
    )
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Find both"})
    assert rpc.session_event(session_id)["type"] == "tool.start"
    waits.hold.wait_reached()
    assert rpc.session_event(session_id)["type"] == "tool.waiting"

    stopped = rpc.call("session.interrupt", {"session_id": session_id})
    events = rpc.events_until_complete()

    assert stopped == {"status": "interrupted"}
    assert events[-1]["payload"]["status"] == "interrupted"
    assert waits == [30]
    assert fake_google.searches(GMAIL) == ["contract"]


def test_a_busy_outlook_send_is_tried_again_without_a_second_draft(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    waits: list[float],
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["raj@acme.com"], "subject": "Hi", "body": "Hello."},
            call_id="call-1",
        )
    )
    fake_openai.reply("Waiting for you.")
    session_id = rpc.call("session.create")["session_id"]
    fake_microsoft.throttle(1, retry_after=4, only="/send")
    events = rpc.submit(session_id, "Email Raj")
    from tests.api.action_decisions import commit

    assert commit(fake_openai, rpc, events)["status"] == "sent"

    box = fake_microsoft.mailbox(OUTLOOK)
    assert next(e["payload"] for e in events if e["type"] == "tool.complete")["ok"]
    assert (len(box.sent), len(box.saved), waits) == (1, 0, [4])


def test_a_busy_outlook_upload_is_tried_again_without_a_second_attachment(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    waits: list[float],
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, OUTLOOK)
    deck = bytes(range(256)) * (5 * 1024 * 4)
    fake_microsoft.drive(OUTLOOK).add(OneDriveFile("i1", "Deck.pptx", deck))
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "to": ["raj@acme.com"],
                "subject": "Deck",
                "body": "Attached.",
                "attachments": [{"file_id": "drive-1/i1"}],
            },
            call_id="call-1",
        )
    )
    fake_openai.reply("Waiting for you.")
    session_id = rpc.call("session.create")["session_id"]
    fake_microsoft.throttle(1, retry_after=4, only="AttachmentSessions")
    events = rpc.submit(session_id, "Send Raj the deck")
    from tests.api.action_decisions import commit

    assert commit(fake_openai, rpc, events)["status"] == "sent"

    box = fake_microsoft.mailbox(OUTLOOK)
    assert next(e["payload"] for e in events if e["type"] == "tool.complete")["ok"]
    [sent] = box.sent
    [attached] = sent.attachments
    assert base64.b64decode(attached["contentBytes"]) == deck
    assert (len(box.drafts), waits) == (1, [4])
