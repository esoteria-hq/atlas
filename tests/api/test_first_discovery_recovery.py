"""Discovery isolates unavailable evidence and follows independent outcomes in one conversation."""

import json
import time
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_first_discovery import app_options, discovery_result, settled_discovery
from tests.fakes.clock import MovableClock
from tests.fakes.discovery_scripts import script_discovery
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

__all__ = ["app_options"]


class UnavailableMail(FakeGoogle):
    no_message_ids = False
    aliases_unavailable = False
    broken_thread = ""
    draft_unavailable = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if (
            self.draft_unavailable
            and request.method == "POST"
            and request.url.path.endswith("/drafts")
        ):
            return httpx.Response(503, json={"error": {"message": "Drafts unavailable"}})
        if self.aliases_unavailable and request.url.path.endswith("/settings/sendAs"):
            raise httpx.ReadTimeout("Alias metadata unavailable", request=request)
        if self.broken_thread and request.url.path.endswith("/threads/" + self.broken_thread):
            return httpx.Response(404, json={"error": {"message": "Conversation deleted"}})
        response = await super().handle_async_request(request)
        if (
            self.no_message_ids
            and response.is_success
            and request.url.host == "gmail.googleapis.com"
        ):
            body = response.json()
            for message in [body] if "payload" in body else body.get("messages", []):
                payload = message.get("payload", {})
                payload["headers"] = [
                    h for h in payload.get("headers", []) if h["name"].lower() != "message-id"
                ]
            return httpx.Response(response.status_code, json=body)
        return response


@pytest.fixture
def fake_google(clock: MovableClock) -> UnavailableMail:
    return UnavailableMail(clock)


def _mail(clock: MovableClock, thread: str, text: str) -> Mail:
    return Mail(
        thread,
        sender="buyer@buyer.com",
        to="rep@acme.com",
        subject="Pilot next steps",
        text=text,
        received=int((clock().timestamp() - 4 * 86400) * 1000),
    )


def test_unavailable_alias_metadata_does_not_block_primary_mail(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We approved the pilot. Please send the order form."
    fake_google.aliases_unavailable = True
    fake_google.mailbox("rep@acme.com").add(_mail(clock, "pilot", quote))
    script_discovery(fake_openai, discovery_result("pilot", quote))
    fake_openai.reply("There are no further independent obligations.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc, count=1)
    assert len(state["findings"]) == 1
    assert state["accounts"][0]["problem"] is None


def test_an_unreadable_thread_does_not_hide_a_valid_neighbor(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We approved the pilot. Please send the order form."
    box = fake_google.mailbox("rep@acme.com")
    box.add(_mail(clock, "gone", "This conversation was deleted."))
    box.add(_mail(clock, "pilot", quote))
    fake_google.broken_thread = "gone"
    script_discovery(fake_openai, discovery_result("pilot", quote))
    fake_openai.reply("There are no further independent obligations in the readable conversation.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc, count=1)
    assert len(state["findings"]) == 1
    assert state["accounts"][0]["complete"] is False
    assert state["accounts"][0]["problem"]
    assert rpc.call("execution.list")["cards"][0]["needs_you"] is False


def test_two_independent_obligations_in_one_thread_can_both_surface(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    first = "Please send the pilot pricing."
    second = "Also arrange a separate security review with our IT team."
    fake_google.mailbox("rep@acme.com").add(_mail(clock, "pilot", first + " " + second))
    script_discovery(fake_openai, discovery_result("pilot", first))
    script_discovery(fake_openai, discovery_result("pilot", second))
    fake_openai.reply("Both independent obligations have been surfaced; no other finding remains.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc, count=2)
    assert {finding["quote"] for finding in state["findings"]} == {first, second}
    assert len(rpc.call("execution.list")["cards"]) == 2
    assert first in str(fake_openai.requests[2]["input"])


def test_requoting_the_same_obligation_does_not_consume_another_slot(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We approved the pilot. Please send the order form."
    fake_google.mailbox("rep@acme.com").add(_mail(clock, "pilot", quote))
    script_discovery(fake_openai, discovery_result("pilot", "Please send the order form."))
    script_discovery(fake_openai, discovery_result("pilot", quote, kind="stalled"))
    fake_openai.reply("The existing finding already owns this outcome.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 5:
        assert time.monotonic() < deadline
        time.sleep(0.03)
    state = settled_discovery(rpc, count=1)
    assert len(state["findings"]) == 1
    assert len(rpc.call("execution.list")["cards"]) == 1


@pytest.mark.parametrize(
    "urgent,explicit,qualifies", [(False, False, False), (True, False, True), (False, True, True)]
)
def test_weekend_default_yields_to_supported_urgency_and_explicit_deadlines(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    urgent: bool,
    explicit: bool,
    qualifies: bool,
) -> None:
    clock.now = datetime(2026, 10, 12, 15, tzinfo=UTC)
    quote = "We approved the pilot. Please send the order form before Sunday. It is urgent."
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text=quote,
            received=int(datetime(2026, 10, 9, 15, tzinfo=UTC).timestamp() * 1000),
        )
    )
    extra = (
        {"due_at": "2026-10-11T15:00:00+00:00", "deadline_quote": "before Sunday"}
        if explicit
        else {}
    )
    script_discovery(fake_openai, discovery_result("pilot", quote, urgent=urgent, **extra))
    fake_openai.reply("No further independent finding qualifies.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc, count=int(qualifies))
    assert len(state["findings"]) == int(qualifies)


def test_calendar_only_consent_does_not_start_a_mail_discovery_clock(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
) -> None:
    from tests.api.google_accounts import sign_in

    fake_google.accept_code(
        "calendar-only",
        "rep@acme.com",
        scopes=[
            "openid",
            "email",
            "https://www.googleapis.com/auth/calendar",
        ],
    )
    fake_openai.reply("Calendar connected; no mail access exists.")
    sign_in(rpc, browser, "calendar-only")
    assert rpc.call("discovery.status")["started_at"] is None
    assert rpc.call("discovery.status")["findings"] == []


def test_researched_outcome_survives_a_later_private_draft_failure(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We approved the pilot. Please send the order form."
    fake_google.mailbox("rep@acme.com").add(_mail(clock, "pilot", quote))
    fake_google.draft_unavailable = True
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "buyer-pilot-order",
                    "text": "Buyer needs an order form.",
                    "done_when": "The buyer receives the approved order form.",
                    "next": "Prepare a private reply from available context.",
                    "waiting_on": "user",
                    "check_at": clock().timestamp() + 3600,
                    "evidence": quote,
                }
            ),
        )
    )
    hold = Hold()
    fake_openai.reply(
        hold,
        ToolCall(
            "SaveEmailDraft",
            {
                "thread_id": "pilot",
                "body": "I will send the approved order form. Best, Rep",
            },
        ),
    )
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    hold.wait_reached()
    outputs = [
        json.loads(p["output"])
        for p in fake_openai.requests[-1]["input"]
        if p.get("type") == "function_call_output"
    ]
    assert "item" in outputs[-1], outputs
    item = outputs[-1]["item"]
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    script_discovery(
        fake_openai,
        discovery_result(
            "pilot",
            quote,
            outcome_id=item["id"],
            text="The buyer is waiting for the order form. A private draft could not be saved.",
        ),
    )
    fake_openai.reply("The existing finding owns this outcome; no other discovery remains.")
    hold.release()
    state = settled_discovery(rpc, count=1)
    assert len(state["findings"]) == 1
    request = str(fake_openai.requests[-2]["input"])
    assert item["id"] in request
    assert "The buyer receives the approved order form." in request
    assert fake_google.sent("rep@acme.com") == []
    assert fake_google.drafts("rep@acme.com") == []
    assert not rpc.call("execution.list")["cards"][0]["needs_you"]
    assert rpc.call("routine.list")["routines"] == []


def test_an_item_first_discovery_keeps_is_checked_at_its_next_check(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """Live 2026-11-11 (rowanvholland10): four items first discovery kept had a Next check 39
    hours overdue and nothing set to run it. Every Open item is checked at its Next check, however
    it was made."""
    quote = "We approved the pilot. Please send the order form."
    mailbox = "rep@acme.com"  # allow-word: rep - the fake mailbox's address
    fake_google.mailbox(mailbox).add(_mail(clock, "pilot", quote))
    script_discovery(
        fake_openai,
        discovery_result("pilot", quote),
        outcome_goal="buyer-order",
        check_at=clock().timestamp() + 3600,
    )
    connect_google(rpc, browser, fake_google, mailbox)
    settled_discovery(rpc, count=1)
    item = next(
        output["item"]["id"]
        for request in fake_openai.requests
        for part in request.get("input", [])
        if part.get("type") == "function_call_output"
        and "item" in (output := json.loads(part["output"]))
    )
    following = f"This run follows up Open item {item}"
    fake_openai.reply("Nothing has changed; stay quiet.", when=lambda r: following in str(r))

    clock.now = clock() + timedelta(hours=2)

    deadline = time.monotonic() + HANG_GUARD
    while not any(following in str(request) for request in fake_openai.requests):
        assert time.monotonic() < deadline, "the item's check never ran"
        time.sleep(0.05)


def test_disjoint_quotes_for_one_retained_outcome_still_have_one_card(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We approved the pilot. Please send the order form."
    fake_google.mailbox("rep@acme.com").add(_mail(clock, "pilot", quote))
    script_discovery(
        fake_openai,
        discovery_result("pilot", "We approved the pilot.", kind="stalled"),
        outcome_goal="buyer-order",
    )
    script_discovery(
        fake_openai,
        discovery_result("pilot", "Please send the order form."),
        outcome_goal="buyer-order",
    )
    fake_openai.reply("This is the same retained outcome; no other independent finding remains.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 5:
        assert time.monotonic() < deadline
        time.sleep(0.03)
    state = settled_discovery(rpc, count=1)
    assert len(state["findings"]) == 1
    assert len(rpc.call("execution.list")["cards"]) == 1


def test_reconnect_keeps_unfinished_obligations_and_identity_without_message_id(
    rpc: Rpc,
    browser: TestClient,
    fake_google: UnavailableMail,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    first = "Please send pilot pricing."
    second = "Also arrange the separate security review."
    fake_google.no_message_ids = True
    fake_google.mailbox("rep@acme.com").add(_mail(clock, "pilot", first + " " + second))
    script_discovery(fake_openai, discovery_result("pilot", first))
    hold = Hold()
    fake_openai.reply(hold, ToolCall("ReadEmailThread", {"thread_id": "pilot"}))
    original = connect_google(rpc, browser, fake_google, "rep@acme.com")
    hold.wait_reached()
    before = rpc.call("discovery.status")
    held_task = next(t["id"] for t in rpc.call("task.list")["tasks"] if t["status"] == "running")
    assert len(before["findings"]) == 1
    outputs = [
        json.loads(p["output"])
        for request in fake_openai.requests
        for p in request["input"]
        if p.get("type") == "function_call_output"
    ]
    outcome = next(output["item"]["id"] for output in outputs if "item" in output)
    rpc.call("connection.remove", {"connection_id": original})
    fake_openai.reply(discovery_result("pilot", first, outcome_id=outcome))
    script_discovery(fake_openai, discovery_result("pilot", second))
    fake_openai.reply("Both independent obligations already have their findings.")
    again = connect_google(rpc, browser, fake_google, "rep@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while any(
        t["status"] in {"ready", "running"} and t["id"] != before["findings"][0]["task_id"]
        for t in rpc.call("task.list")["tasks"]
        if t["id"] == held_task
    ):
        assert time.monotonic() < deadline
        time.sleep(0.03)
    hold.release()
    state = settled_discovery(rpc, count=2)
    assert again != original
    assert state["started_at"] == before["started_at"]
    assert len(state["accounts"]) == 1
    assert {f["quote"] for f in state["findings"]} == {first, second}
    assert len(rpc.call("execution.list")["cards"]) == 2
