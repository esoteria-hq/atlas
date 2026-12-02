"""Promises on the Rolodex's pages reach proactive Atlas through the public Profile lifecycle:
each with its source note and quietly, a distinct promise in a shared thread doesn't resume a
paused outcome, and a promise leaving its page advances the outcome that tracked it."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store import promise_observations
from atlas.store.db import connect
from tests.api.open_item_writes import file_call
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.rolodex_page_records import keep, note, person
from tests.waits import HANG_GUARD

SCOPE_NOTE = '# Meeting, 8 Oct\n\nYou: "I\'ll send the new scope tomorrow." (calendar acme-sync)\n'


def owed(what: str, who: str = "user", source: str = "raw/2026/10/mt-1.md") -> dict[str, str]:
    return {"who": who, "what": what, "due": "2026-10-16", "source": source}


def application(fake_openai: FakeOpenAI, clock: MovableClock) -> Any:
    return create_app(
        openai=fake_openai.client(),
        providers=Providers(),
        clock=clock,
        observe_sources=True,
        learn_your_voice=False,
    )


def test_a_promise_on_a_page_reaches_atlas_quietly_with_its_source_note(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    keep(
        note("raw/2026/10/mt-1.md", SCOPE_NOTE),
        person("Dan Reyes", "dan@acme.com", owes=[owed("Send new scope")]),
    )
    fake_openai.reply("The promise was assessed quietly.")
    app = application(fake_openai, clock)
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        deadline = time.monotonic() + HANG_GUARD
        while not fake_openai.requests:
            assert time.monotonic() < deadline, "The promise never reached Atlas."
            time.sleep(0.02)
        said = json.dumps(fake_openai.requests[0]["input"])
        assert "people/dan-reyes.md#Send new scope" in said
        assert "quoted_promise.changed" in said
        assert "I'll send the new scope tomorrow." in said
        assert rpc.call("execution.list")["cards"] == []
        time.sleep(0.8)
        assert len(fake_openai.requests) == 1


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_a_distinct_quoted_promise_in_a_shared_thread_does_not_resume_a_paused_outcome(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    from tests.api.model_calls import wait_calls
    from tests.api.test_open_item_identity import perform
    from tests.fakes.fake_openai import ToolCall

    now = clock().timestamp()
    keep(person("Dan Reyes", "dan@acme.com", owes=[owed("Send the invoice")]))
    invoice = "people/dan-reyes.md#Send the invoice"
    shared = {"source": "mail.thread", "connection_id": "historic-mail", "resource": "deal-thread"}

    def track(goal: str, text: str, done_when: str) -> ToolCall:
        return ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": goal,
                    "text": text,
                    "done_when": done_when,
                    "next": text,
                    "waiting_on": "user",
                    "check_at": now + 86400,
                    "source_refs": [shared],
                    "evidence": text,
                }
            ),
        )

    fake_openai.reply(track("invoice-outcome", "Send the promised invoice.", "Invoice is paid."))
    fake_openai.reply("Invoice obligation tracked quietly.")
    app = create_app(
        openai=fake_openai.client(),
        providers=Providers(),
        clock=clock,
        observe_sources=True,
        learn_your_voice=False,
    )
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 2)
        first = returned_item(fake_openai)
        assert any(ref["resource"] == invoice for ref in first["source_refs"])
        session = rpc.call("session.create")["session_id"]
        paused = perform(
            fake_openai,
            rpc,
            session,
            {
                "action": "edit",
                "id": first["id"],
                "expected_revision": first["revision"],
                "monitoring": "paused",
                "inactive_reason": "Rep paused invoice follow-up.",
                "evidence": "Rep: pause invoice follow-up.",
            },
        )["item"]
        fake_openai.reply(
            track(
                "security-review",
                "Prepare the promised security review.",
                "Security review is delivered.",
            )
        )
        fake_openai.reply("The distinct security review is tracked; the invoice remains paused.")
        before = len(fake_openai.requests)
        keep(
            person(
                "Dan Reyes",
                "dan@acme.com",
                owes=[owed("Send the invoice"), owed("Prepare the security review")],
            )
        )
        security = "people/dan-reyes.md#Prepare the security review"
        wait_calls(rpc, fake_openai, before + 2)
        second = returned_item(fake_openai)

        assert second["id"] != paused["id"]
        assert second["monitoring"] == "active"
        assert any(ref["resource"] == security for ref in second["source_refs"])
        state = perform(fake_openai, rpc, session, {"action": "get", "id": paused["id"]})["item"]
        assert state["monitoring"] == "paused" and state["revision"] == paused["revision"]
        assert rpc.call("execution.list")["cards"] == []


def test_a_kept_promise_leaving_its_page_advances_its_linked_outcome_without_closing_the_goal(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.fakes.fake_openai import ToolCall

    keep(person("Priya Shah", "priya@acme.com", owes=[owed("Send scope")]))
    promise = "people/priya-shah.md#Send scope"
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "acme-acceptance",
                    "text": "Scope remains to send.",
                    "done_when": "Customer accepts the pilot.",
                    "next": "Prepare the scope.",
                    "waiting_on": "user",
                    "check_at": clock().timestamp() + 86400,
                    "evidence": "The quoted promise is one step toward pilot acceptance.",
                }
            ),
        )
    )
    fake_openai.reply("The outcome is tracked privately.")
    app = application(fake_openai, clock)
    with rep_client(app) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        deadline = time.monotonic() + HANG_GUARD
        while len(fake_openai.requests) < 2 or any(
            task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
        ):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        item = returned_item(fake_openai)
        assert item["source_refs"][0]["resource"] == promise
        words = "Scope sent; the customer still needs to accept the pilot."
        fake_openai.reply(
            ToolCall(
                "UpdateOpenItems",
                file_call(
                    {
                        "action": "advance",
                        "id": item["id"],
                        "expected_revision": 1,
                        "text": "Scope sent; customer acceptance remains.",
                        "next": "Follow acceptance.",
                        "waiting_on": "them",
                        "evidence": words,
                    }
                ),
            )
        )
        fake_openai.reply("The promise is kept; acceptance stays pending, quietly.")
        # The reading that read the user's "I sent the scope" takes it off Priya's page.
        keep(person("Priya Shah", "priya@acme.com"))
        while len(fake_openai.requests) < 4 or any(
            task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
        ):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        closed = json.dumps(fake_openai.requests[2]["input"])
        assert promise in closed and "left the person's Rolodex page" in closed
        advanced = returned_item(fake_openai)
        assert advanced["id"] == item["id"] and advanced["status"] == "open"
        assert advanced["waiting_on"] == "them"
        assert advanced["done_when"] == "Customer accepts the pilot."
        assert rpc.call("execution.list")["cards"] == []
    with closing(connect()) as database:
        assert promise_observations.pending_promises(database, clock().timestamp()) == []


def test_a_reply_in_another_thread_advances_the_outcome_and_fyi_creates_no_wait(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.api.google_accounts import connect_google
    from tests.api.test_open_item_identity import perform
    from tests.api.test_source_observers import gmail_tells_atlas
    from tests.fakes.fake_openai import ToolCall
    from tests.fakes.google_data import Mail

    fake_openai.reply("Account assessed quietly.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while not fake_openai.requests or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    session = rpc.call("session.create")["session_id"]
    item = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "add",
            "goal_key": "cross-thread-payment",
            "text": "Pricing sent; PO remains.",
            "done_when": "Invoice payment is verified.",
            "next": "Read the customer PO reply.",
            "waiting_on": "them",
            "check_at": clock().timestamp() + 86400,
            "source_refs": [
                {
                    "source": "mail.thread",
                    "connection_id": "original-sales-account",
                    "resource": "original-pricing-thread",
                }
            ],
            "evidence": "Rep asked to follow payment after pricing; the customer promised a PO.",
        },
    )["item"]
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "advance",
                    "id": item["id"],
                    "expected_revision": 1,
                    "text": "PO received in another thread; invoice preparation remains.",
                    "next": "Prepare the invoice with the PO details.",
                    "waiting_on": "user",
                    "evidence": "The current customer email says PO ACME-123 is attached.",
                }
            ),
        )
    )
    fake_openai.reply("The same payment outcome advanced quietly.")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "separate-po-thread",
            sender="Buyer <buyer@customer.com>",
            subject="PO ACME-123",
            text="PO ACME-123 is attached. Please issue the invoice.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    await_requests(rpc, fake_openai, 5)
    state = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})["item"]
    assert state["status"] == "open" and state["waiting_on"] == "user"
    assert {ref["resource"] for ref in state["source_refs"]} == {
        "original-pricing-thread",
        "separate-po-thread",
    }
    fake_openai.reply("FYI and an acknowledgement need no reply or new pending outcome.")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "fyi-thread",
            sender="rep@acme.com",
            to="Buyer <buyer@customer.com>",
            subject="FYI",
            text="FYI, thanks for the update.",
            received=int(clock().timestamp() * 1000),
        )
    )
    before = len(fake_openai.requests)
    gmail_tells_atlas(account, clock)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) == before or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert perform(fake_openai, rpc, session, {"action": "search"})["total"] == 1
    assert rpc.call("execution.list")["cards"] == []


def returned_item(fake_openai: FakeOpenAI) -> dict[str, Any]:
    return next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )


def await_requests(rpc: Rpc, fake_openai: FakeOpenAI, minimum: int) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < minimum or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
