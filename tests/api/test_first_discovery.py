"""First-time mail onboarding brings useful ordinary cards through the public Profile lifecycle."""

import json
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import vault
from atlas.store.db import connect
from atlas.vault_entries import ContactDetails
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.discovery_scripts import script_discovery
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def quiet_after_explicit_findings(fake_openai: FakeOpenAI) -> None:
    fake_openai.fallback_reply(
        "No further independent supported finding remains.",
        when=lambda body: any(t["name"] == "PublishFirstDiscovery" for t in body.get("tools", [])),
    )


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True, "discover_mail": True}


def test_new_mail_onboarding_brings_a_source_backed_card_without_waiting_for_reading(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    now = clock().timestamp()
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "pricing",
            sender="Sarah <sarah@buyer.com>",
            to="rep@acme.com",
            subject="Pilot pricing",
            text="We want to start the pilot. Please send pricing.",
            received=int((now - 4 * 86400) * 1000),
        )
    )
    script_discovery(
        fake_openai,
        ToolCall(
            "PublishFirstDiscovery",
            {
                "title": "Sarah is waiting for pilot pricing",
                "text": (
                    "Sarah asked for pilot pricing four days ago. Her request is still unanswered."
                ),
                "category": "grow",
                "reason": "An interested buyer is waiting to proceed.",
                "kind": "request",
                "thread_id": "pricing",
                "message_id": "pricing-1",
                "quote": "We want to start the pilot. Please send pricing.",
                "urgent": False,
            },
        ),
    )
    connection = connect_google(rpc, browser, fake_google, "rep@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards:
            break
        assert time.monotonic() < deadline, "First discovery never produced a useful card."
        time.sleep(0.05)
    assert len(cards) == 1
    assert cards[0]["title"] == "Sarah is waiting for pilot pricing"
    assert "unanswered" in cards[0]["communication"]
    status = rpc.call("discovery.status")
    assert status["started_at"] == now
    assert status["window_after"] == now - timedelta(days=30).total_seconds()
    assert len(status["findings"]) == 1
    assert status["findings"][0]["connection_id"] == connection
    assert status["findings"][0]["quote"] == "We want to start the pilot. Please send pricing."
    assert fake_google.mailbox("rep@acme.com").sent == []
    assert rpc.call("session.list")["sessions"] == []


def discovery_result(thread: str, quote: str, *, kind: str = "request", **extra: Any) -> ToolCall:
    return ToolCall(
        "PublishFirstDiscovery",
        {
            "title": "A buyer is waiting for the next step",
            "text": "A genuine sales conversation still needs attention.",
            "category": "grow",
            "reason": "The buyer wants to proceed.",
            "kind": kind,
            "thread_id": thread,
            "message_id": thread + "-1",
            "quote": quote,
            "urgent": False,
            **extra,
        },
    )


def settled_discovery(rpc: Rpc, *, count: int = 0) -> dict[str, Any]:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        status = rpc.call("discovery.status")
        if (
            len(status["findings"]) >= count
            and status["state"]
            in {
                "empty",
                "ready",
                "partial",
                "retry",
            }
            and all(t["status"] not in {"ready", "running"} for t in rpc.call("task.list")["tasks"])
        ):
            return status
        assert time.monotonic() < deadline, (status, rpc.call("task.list"))
        time.sleep(0.03)


def test_finds_a_request_beyond_a_noisy_initial_sample_without_questions(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We approved the pilot. Could you send the next steps?"
    box = fake_google.mailbox("rep@acme.com")
    now = clock().timestamp()
    box.add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text=quote,
            received=int((now - 4 * 86400) * 1000),
        )
    )
    for number in range(12):
        box.add(
            Mail(
                f"bulk-{number}",
                sender="newsletter@bulk.com",
                subject="News",
                text="The daily news.",
                received=int((now - 100 - number) * 1000),
                headers={"List-ID": "<newsletter.bulk.com>"},
            )
        )
    script_discovery(fake_openai, discovery_result("pilot", quote))
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc, count=1)
    assert len(state["findings"]) == 1
    offered = {t["name"] for t in fake_openai.requests[0]["tools"]}
    assert "PublishFirstDiscovery" in offered
    assert "AskUserQuestion" not in offered and "RequestTakeOver" not in offered
    assert "Task" not in offered
    assert rpc.call("execution.list")["cards"][0]["needs_you"] is False


@pytest.mark.parametrize(
    "answered,age,quote",
    [
        (True, 4, "Please send the pilot pricing."),
        (False, 0.1, "Please send the pilot pricing."),
        (False, 4, "A quote that never appeared in the message."),
    ],
)
def test_stale_young_or_ungrounded_claims_do_not_become_findings(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    answered: bool,
    age: float,
    quote: str,
) -> None:
    now = clock().timestamp()
    box = fake_google.mailbox("rep@acme.com")
    box.add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text="Please send the pilot pricing.",
            received=int((now - age * 86400) * 1000),
        )
    )
    if answered:
        box.add(
            Mail(
                "pilot",
                sender="rep@acme.com",
                to="buyer@buyer.com",
                subject="Pilot",
                text="Here is the pricing you requested.",
                received=int((now - 100) * 1000),
                labels=("SENT",),
            )
        )
    script_discovery(fake_openai, discovery_result("pilot", quote))
    fake_openai.reply("No supported unresolved finding remains.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc)
    assert state["findings"] == []
    assert rpc.call("execution.list")["cards"] == []
    assert box.sent == []


def test_a_request_the_user_only_drafted_an_answer_to_is_still_unanswered(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    now = clock().timestamp()
    quote = "Please send the pilot pricing."
    box = fake_google.mailbox("rep@acme.com")
    box.add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text=quote,
            received=int((now - 4 * 86400) * 1000),
        ),
        Mail(
            "pilot",
            sender="rep@acme.com",
            to="buyer@buyer.com",
            subject="Re: Pilot",
            text="Here is the pricing you requested.",
            received=int((now - 100) * 1000),
            labels=("DRAFT",),
        ),
    )
    script_discovery(fake_openai, discovery_result("pilot", quote))

    connect_google(rpc, browser, fake_google, "rep@acme.com")

    state = settled_discovery(rpc, count=1)
    assert [finding["quote"] for finding in state["findings"]] == [quote]
    assert box.sent == []
    # The mail the run was shown says the reply is a draft nobody received.
    shown = json.dumps(fake_openai.requests[0], ensure_ascii=False)
    assert "Here is the pricing you requested." in shown
    assert "Unsent draft, saved in the user's mailbox: nobody has received it." in shown


def test_a_promise_in_the_users_unsent_draft_was_never_made(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    now = clock().timestamp()
    promise = "I will send the signed contract by Friday."
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "contract",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Contract",
            text="When can we expect the signed contract?",
            received=int((now - 5 * 86400) * 1000),
        ),
        Mail(
            "contract",
            sender="rep@acme.com",
            to="buyer@buyer.com",
            subject="Contract",
            text=promise,
            received=int((now - 4 * 86400) * 1000),
            labels=("DRAFT",),
        ),
    )
    script_discovery(
        fake_openai, discovery_result("contract", promise, kind="promise", message_id="contract-2")
    )
    fake_openai.reply("No supported unresolved finding remains.")

    connect_google(rpc, browser, fake_google, "rep@acme.com")

    assert settled_discovery(rpc)["findings"] == []
    assert rpc.call("execution.list")["cards"] == []


def test_one_profile_gets_at_most_three_distinct_initial_findings(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    now = clock().timestamp()
    box = fake_google.mailbox("rep@acme.com")
    # Four batches of four; each run finds the newest conversation of its own batch.
    for number in range(16):
        quote = f"We want pilot option {number}. Please send the next steps."
        thread = f"pilot-{number}"
        box.add(
            Mail(
                thread,
                sender=f"buyer{number}@buyer.com",
                to="rep@acme.com",
                subject="Pilot",
                text=quote,
                received=int((now - 4 * 86400 + number) * 1000),
            )
        )
    for number in (15, 11, 7, 3):
        script_discovery(
            fake_openai,
            discovery_result(
                f"pilot-{number}", f"We want pilot option {number}. Please send the next steps."
            ),
        )
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc, count=3)
    assert len(state["findings"]) == 3
    assert len(rpc.call("execution.list")["cards"]) == 3
    assert len(fake_openai.requests) == 6


def test_existing_connected_users_are_excluded_without_disabling_ordinary_assessment(
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from atlas.api.app import create_app
    from atlas.integrations.providers import Providers
    from tests.api.rep_client import rep_client

    def app(*, enabled: bool):
        return create_app(
            providers=Providers(fake_google.provider()),
            openai=fake_openai.client(),
            clock=clock,
            observe_sources=enabled,
            discover_mail=enabled,
            learn_your_voice=False,
            run_briefs=False,
        )

    with rep_client(app(enabled=False)) as browser, browser.websocket_connect("/ws") as socket:
        connect_google(Rpc(socket), browser, fake_google, "rep@acme.com")
    fake_openai.reply("Reviewed the existing connection privately.")
    with rep_client(app(enabled=True)) as browser, browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        deadline = time.monotonic() + HANG_GUARD
        while True:
            state = rpc.call("discovery.status")
            if state["state"] != "waiting":
                break
            assert time.monotonic() < deadline
            time.sleep(0.03)
        assert state["state"] == "excluded"
        assert state["started_at"] is None
        from tests.api.model_calls import wait_calls

        wait_calls(rpc, fake_openai, 1)
        assert len(fake_openai.requests) == 1


def test_a_buyer_withdrawing_during_research_prevents_a_stale_card(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.fakes.fake_openai import Hold

    quote = "We want to proceed with a pilot. Please send pricing."
    box = fake_google.mailbox("rep@acme.com")
    box.add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text=quote,
            received=int((clock().timestamp() - 4 * 86400) * 1000),
        )
    )
    hold = Hold()
    script_discovery(fake_openai, hold, discovery_result("pilot", quote))
    fake_openai.reply("The buyer withdrew the request; there is no useful discovery.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    hold.wait_reached()
    box.add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text="Please disregard my request. We are no longer evaluating.",
            received=int(clock().timestamp() * 1000),
        )
    )
    hold.release()
    state = settled_discovery(rpc)
    assert state["findings"] == []
    assert rpc.call("execution.list")["cards"] == []


def test_outlook_has_the_same_first_discovery_behavior(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: "FakeMicrosoft",
    fake_openai: FakeOpenAI,
) -> None:
    from tests.api.google_accounts import connect_microsoft
    from tests.fakes.fake_microsoft import OutlookMail

    quote = "We want to buy the pilot. Please send the order form."
    fake_microsoft.mailbox("rep@acme.com").add(
        OutlookMail(
            "outlook-message",
            "outlook-thread",
            "buyer@buyer.com",
            "Pilot order",
            text=quote,
            to=["rep@acme.com"],
            received="2026-10-05T15:00:00Z",
        )
    )
    script_discovery(
        fake_openai,
        ToolCall(
            "PublishFirstDiscovery",
            {
                "title": "Your buyer is waiting for the pilot order",
                "text": "The buyer asked for the pilot order form and is still waiting.",
                "category": "grow",
                "reason": "A buyer is ready to proceed.",
                "kind": "request",
                "thread_id": "outlook-thread",
                "message_id": "outlook-message",
                "quote": quote,
                "urgent": False,
            },
        ),
    )
    connection = connect_microsoft(rpc, browser, fake_microsoft, "rep@acme.com")
    state = settled_discovery(rpc, count=1)
    assert state["findings"][0]["connection_id"] == connection
    assert state["findings"][0]["message_id"] == "outlook-message"
    assert "outlook" in rpc.call("execution.list")["cards"][0]["communication"].lower()


@pytest.mark.parametrize(
    "kind,sender,quote,extra",
    [
        (
            "promise",
            "rep@acme.com",
            "I will send the revised proposal by October 6.",
            {"due_at": "2026-10-06T17:00:00+00:00", "deadline_quote": "by October 6"},
        ),
        ("stalled", "buyer@buyer.com", "We want a demo. Could you suggest times?", {}),
    ],
)
def test_own_promises_and_interested_buyers_produce_normal_evidenced_cards(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    kind: str,
    sender: str,
    quote: str,
    extra: dict[str, str],
) -> None:
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "next-step",
            sender=sender,
            to="buyer@buyer.com" if kind == "promise" else "rep@acme.com",
            subject="Pilot next step",
            text=quote,
            received=int((clock().timestamp() - 4 * 86400) * 1000),
            labels=("SENT",) if kind == "promise" else (),
        )
    )
    script_discovery(fake_openai, discovery_result("next-step", quote, kind=kind, **extra))
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc, count=1)
    assert state["findings"][0]["kind"] == kind
    assert state["findings"][0]["quote"] == quote
    assert not rpc.call("execution.list")["cards"][0]["needs_you"]


def test_dismissing_a_finding_preserves_its_delivery_and_original_clock(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We are ready to proceed. Please send pricing."
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text=quote,
            received=int((clock().timestamp() - 4 * 86400) * 1000),
        )
    )
    script_discovery(fake_openai, discovery_result("pilot", quote))
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    before = settled_discovery(rpc, count=1)
    card = rpc.call("execution.list")["cards"][0]
    rpc.call("execution.attention", {"task_id": card["id"], "action": "dismiss"})
    assert rpc.call("execution.list")["cards"] == []
    clock.now += timedelta(minutes=5)
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    after = rpc.call("discovery.status")
    assert after["started_at"] == before["started_at"]
    assert after["findings"] == before["findings"]
    assert rpc.call("execution.list")["cards"] == []


def test_actual_visibility_is_recorded_once_and_never_inferred_from_card_listing(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We approved the pilot. Please send the order form."
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text=quote,
            received=int((clock().timestamp() - 4 * 86400) * 1000),
        )
    )
    script_discovery(fake_openai, discovery_result("pilot", quote))
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    before = settled_discovery(rpc, count=1)
    finding = before["findings"][0]
    assert finding["seen_at"] is None
    assert before["target_at"] == before["started_at"] + 1800
    assert rpc.call("discovery.seen", {"task_id": "unknown"}) == {"recorded": False}
    rpc.call("discovery.seen", {"task_id": finding["task_id"]})
    seen = rpc.call("discovery.status")["findings"][0]["seen_at"]
    clock.now += timedelta(minutes=2)
    rpc.call("discovery.seen", {"task_id": finding["task_id"]})
    assert rpc.call("discovery.status")["findings"][0]["seen_at"] == seen


def test_one_unavailable_mailbox_does_not_block_another_mailbox_or_create_homework(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We are ready to buy. Please send the order form."
    fake_google.time_out_gmail("unavailable@acme.com")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "order",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot order",
            text=quote,
            received=int((clock().timestamp() - 4 * 86400) * 1000),
        )
    )
    script_discovery(fake_openai, discovery_result("order", quote))
    connect_google(rpc, browser, fake_google, "unavailable@acme.com")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    state = settled_discovery(rpc, count=1)
    assert len(state["findings"]) == 1
    assert any(account["problem"] for account in state["accounts"])
    assert len(rpc.call("execution.list")["cards"]) == 1
    assert not rpc.call("execution.list")["cards"][0]["needs_you"]


def test_removing_and_readding_the_same_mailbox_preserves_one_coverage_record(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    quote = "We want to start a pilot. Please send pricing."
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "pilot",
            sender="buyer@buyer.com",
            to="rep@acme.com",
            subject="Pilot",
            text=quote,
            received=int((clock().timestamp() - 4 * 86400) * 1000),
        )
    )
    script_discovery(fake_openai, discovery_result("pilot", quote))
    first = connect_google(rpc, browser, fake_google, "rep@acme.com")
    before = settled_discovery(rpc, count=1)
    rpc.call("connection.remove", {"connection_id": first})
    clock.now += timedelta(minutes=1)
    again = connect_google(rpc, browser, fake_google, "rep@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while True:
        after = rpc.call("discovery.status")
        if any(a["connection_id"] == again for a in after["accounts"]):
            break
        assert time.monotonic() < deadline
        time.sleep(0.03)
    assert again != first
    assert len(after["accounts"]) == 1
    assert after["accounts"][0]["problem"] is None
    assert after["started_at"] == before["started_at"]
    assert len(after["findings"]) == 1


def test_mail_from_the_users_own_second_address_is_never_someone_waiting_on_them(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The user keeps their own details in the Vault as "Me" (Grok Bot's way).
    monkeypatch.setenv("ATLAS_VAULT_KEY", "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=")
    with closing(connect()) as database:
        vault.save_contact(
            database, ContactDetails(label="Me", emails=["dana.home@gmail.com"]), now=1.0
        )
        database.commit()
    quote = "Can we find 30 minutes for a call this week?"
    fake_google.mailbox("dana@acme.com").add(
        Mail(
            "call",
            sender="Dana Home <dana.home@gmail.com>",
            to="dana@acme.com",
            subject="Call times",
            text=quote,
            received=int((clock().timestamp() - 4 * 86400) * 1000),
        )
    )
    script_discovery(fake_openai, discovery_result("call", quote))

    connect_google(rpc, browser, fake_google, "dana@acme.com")

    assert settled_discovery(rpc)["findings"] == []
    assert rpc.call("execution.list")["cards"] == []
