"""Invariants for E1 warm Open-item workers, pass-through, smart noise filter, handback, and
context-only secondary subscriptions behind `TOKEN_TRIALS`."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.integrations.typesafe import Answers, Question
from atlas.proactive import warm_workers
from atlas.store import observations, open_items
from atlas.store.db import connect
from atlas.tools.registry import definitions
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.waits import quiet_for, until


class RecordingDecider:
    """Test double for Jev that records every decision call and lets tests control wake/sleep."""

    def __init__(self, *, wake: bool = True) -> None:
        self.wake = wake
        self.calls: list[dict[str, Any]] = []

    async def decide(
        self, model: str, state: str, questions: dict[str, Question], *, within: float
    ) -> Answers:
        self.calls.append({"model": model, "state": state, "within": within})
        yes = {name: 0.0 for name in questions if name != "which_item"}
        if self.wake:
            yes["buyer"] = 0.85
        else:
            yes["nothing_to_act_on"] = 0.9
        picked = {"which_item": "none"} if "which_item" in questions else {}
        return Answers(yes, picked, "fake-jev")


def _enable_trial(flag: str | None) -> None:
    if flag is None:
        return
    cfg = paths.config_file()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    existing = cfg.read_text(encoding="utf-8") if cfg.is_file() else ""
    cfg.write_text(f"{existing}\ntoken_trials:\n  {flag}: true\n", encoding="utf-8")


def _mail_obs(
    *,
    subject: str = "Re: Pilot deal",
    body: str = "Let us move forward with 50 seats.",
    auto_submitted: str = "",
    precedence: str = "",
    list_unsubscribe: str = "",
    service_reason: str = "",
) -> observations.Observation:
    return observations.Observation(
        "mail.changed",
        "conn-1",
        "msg-2",
        "msg-2",
        1000.0,
        {
            "message": {
                "provider_id": "msg-2",
                "thread_id": "thread-deal-a",
                "subject": subject,
                "sender": {"address": "buyer@acme.com", "name": "Dana"},
                "auto_submitted": auto_submitted,
                "precedence": precedence,
                "list_unsubscribe": list_unsubscribe,
                "service_reason": service_reason,
            },
            "current_thread": {
                "messages": [
                    {
                        "message_id": "msg-1",
                        "sender": "user@contoso.com",
                        "subject": subject,
                        "text": "Following up on the pilot quote.",
                    },
                    {
                        "message_id": "msg-2",
                        "sender": "buyer@acme.com",
                        "subject": subject,
                        "text": body,
                    },
                ]
            },
            "from_user": False,
        },
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {
            "auto_submitted": "auto-replied",
            "subject": "Automatic reply: Pilot",
            "body": "I am out of office until Monday.",
        },
        {
            "subject": "Out of Office: Pilot quote",
            "body": "Currently away on vacation, back Nov 3.",
        },
        {
            "precedence": "bulk",
            "list_unsubscribe": "<mailto:unsub@news.test>",
            "subject": "Weekly digest",
            "body": "Top 5 SaaS trends this week.",
        },
        {"body": "Thanks!"},
        {"body": "Got it, thanks!"},
        {"body": "Noted."},
        {"body": "Appreciate it!"},
        {"body": "👍"},
        {"body": "Thanks!\n\nOn Tue, User wrote:\n> Here is the revised $40,000 invoice."},
    ],
)
def test_smart_noise_filter_drops_clear_noise(kwargs: dict[str, Any]) -> None:
    decision = warm_workers.noise_filter_decision(_mail_obs(**kwargs))
    assert decision.action == "drop", f"expected drop for {kwargs!r}, got {decision}"


@pytest.mark.parametrize(
    "kwargs",
    [
        {
            "auto_submitted": "auto-replied",
            "subject": "Automatic reply: Pilot",
            "body": (
                "I am no longer with Acme Corp. "
                "Please contact Bob (bob@acme.com) who now owns this deal."
            ),
        },
        {
            "auto_submitted": "auto-replied",
            "subject": "Undeliverable: Pilot quote",
            "body": "Mail delivery failed: 550 User unknown for buyer@acme.com.",
        },
        {"body": "Confirmed"},
        {"body": "Approved"},
        {"body": "Signed"},
        {"body": "Done"},
        {"body": "Sounds good"},
        {"body": "Approved. Proceed."},
        {"body": "Paid."},
        {"body": "Yes, let's proceed."},
        {"body": "Can we move the call to Thursday?"},
        {"body": "Actually make it $55,000 instead of $40,000."},
    ],
)
def test_smart_noise_filter_must_catch_controls_never_dropped(kwargs: dict[str, Any]) -> None:
    decision = warm_workers.noise_filter_decision(_mail_obs(**kwargs))
    assert decision.action == "pass", (
        f"must-catch control dropped or deferred: {kwargs!r} -> {decision}"
    )


def test_smart_noise_filter_defers_transactional_automated_mail_to_jev() -> None:
    obs = _mail_obs(
        precedence="bulk",
        list_unsubscribe="<https://docusign.test/unsub>",
        subject="Completed: Northwind pilot order form",
        body="All parties have signed the order form.",
    )
    decision = warm_workers.noise_filter_decision(obs)
    assert decision.action == "defer_to_jev"


def test_baseline_arm_a_leaves_handback_tool_unoffered(isolated_home: Any) -> None:
    del isolated_home
    assert warm_workers.mode() == "off"
    names = {tool["name"] for tool in definitions("wake_up")}
    assert "HandbackObservation" not in names


def test_warm_arms_offer_handback_tool(isolated_home: Any) -> None:
    del isolated_home
    _enable_trial("warm_open_item_smart")
    assert warm_workers.mode() == "smart"
    names = {tool["name"] for tool in definitions("wake_up")}
    assert "HandbackObservation" in names


def _seed_item(
    database: sqlite3.Connection,
    account: str,
    thread: str,
    *,
    goal_key: str = "deal-a",
    monitoring: str = "active",
    inactive_reason: str = "",
) -> str:
    return open_items.add(
        database,
        {
            "goal_key": goal_key,
            "text": "Northwind pilot quote approval",
            "done_when": "Customer signs the order form",
            "next": "Await customer sign-off",
            "waiting_on": "them",
            "check_at": None if monitoring != "active" else 4102444800,
            "monitoring": monitoring,
            "inactive_reason": inactive_reason,
            "source_refs": [
                {"source": "mail.thread", "connection_id": account, "resource": thread}
            ],
        },
        evidence="Customer requested the pilot quote.",
        task_id="",
        now=1000.0,
    ).id


def _send_mail(
    fake_google: FakeGoogle,
    clock: MovableClock,
    account: str,
    thread: str,
    subject: str,
    body: str,
    *,
    sender: str = "Dana <dana@northwind.io>",
    headers: dict[str, str] | None = None,
) -> None:
    clock.now = clock() + timedelta(seconds=5)
    fake_google.mailbox("user@acme.com").add(
        Mail(
            thread,
            sender=sender,
            subject=subject,
            text=body,
            received=int(clock().timestamp() * 1000),
            headers=headers or {},
        )
    )
    gmail_tells_atlas(account, clock)


def _sessions_for_thread(thread: str) -> list[str]:
    with closing(connect()) as db:
        return [
            str(row[0])
            for row in db.execute(
                "SELECT t.session_id FROM proactive_observations o "
                "JOIN tasks t ON t.id = o.task_id "
                "WHERE json_extract(o.context_json, '$.message.thread_id') = ? "
                "ORDER BY o.received_at, o.rowid",
                (thread,),
            ).fetchall()
        ]


def _wait_all_done(rpc: Rpc, min_tasks: int) -> None:
    def done() -> bool:
        found = rpc.call("task.list")["tasks"]
        return len(found) >= min_tasks and not any(
            t["status"] in {"ready", "running"} for t in found
        )

    until(done)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 15, tzinfo=UTC))


@pytest.fixture
def decider() -> RecordingDecider:
    return RecordingDecider(wake=True)


@pytest.fixture
def app_options(decider: RecordingDecider) -> dict[str, Any]:
    return {
        "run_briefs": False,
        "observe_sources": True,
        "decider": decider,
    }


def test_arm_c_reuses_warm_session_drops_noise_and_respects_turn_cap(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decider: RecordingDecider,
) -> None:
    _enable_trial("warm_open_item_smart")
    config.save_rep_timezone("UTC")
    fake_openai.reply("Connected account reviewed privately.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)

    with closing(connect()) as db:
        _seed_item(db, account, "deal-a-thread")

    # Turn 1 + Turn 2: substantive replies skip Jev and share ONE warm session_id.
    fake_openai.reply("Recorded Turn 1 privately.")
    _send_mail(
        fake_google, clock, account, "deal-a-thread", "Re: Pilot", "Can we get 40 seats at $50k?"
    )
    wait_calls(rpc, fake_openai, 2)
    _wait_all_done(rpc, 2)
    assert len(decider.calls) == 0, (
        "Arm C should pass-through substantive active-item reply without Jev"
    )

    fake_openai.reply("Recorded Turn 2 privately.")
    _send_mail(
        fake_google,
        clock,
        account,
        "deal-a-thread",
        "Re: Pilot",
        "Actually make it 60 seats at $72k.",
    )
    wait_calls(rpc, fake_openai, 3)
    _wait_all_done(rpc, 3)

    sessions_seen = _sessions_for_thread("deal-a-thread")
    assert len(sessions_seen) == 2
    assert sessions_seen[0] == sessions_seen[1], "Turn 2 must reuse Turn 1's warm session_id"
    assert len(decider.calls) == 0

    # Turn 3 is pure-ack noise: Arm C smart filter drops it with 0 LLM calls and 0 Jev calls.
    _send_mail(fake_google, clock, account, "deal-a-thread", "Re: Pilot", "Thanks!")
    assert quiet_for(0.8, lambda: len(fake_openai.requests) > 3), "Arm C must not wake on pure ack"
    assert len(decider.calls) == 0

    # Turn 4 is OOO noise: Arm C smart filter drops it with 0 LLM calls.
    _send_mail(
        fake_google,
        clock,
        account,
        "deal-a-thread",
        "Automatic reply: Re: Pilot",
        "I am out of office until Monday.",
        headers={"Auto-Submitted": "auto-replied"},
    )
    assert quiet_for(0.8, lambda: len(fake_openai.requests) > 3), "Arm C must not wake on pure OOO"
    assert len(decider.calls) == 0

    # Turns 3..6 reuse the same warm session; Turn 7 rotates to a fresh session (MAX_WARM_TURNS=6).
    for turn in range(3, warm_workers.MAX_WARM_TURNS + 2):
        fake_openai.reply(f"Recorded turn {turn}.")
        _send_mail(
            fake_google,
            clock,
            account,
            "deal-a-thread",
            "Re: Pilot",
            f"Update number {turn}: adding {turn * 10} seats to the pilot.",
        )
        wait_calls(rpc, fake_openai, turn + 1)
        _wait_all_done(rpc, turn + 1)
    all_sessions = _sessions_for_thread("deal-a-thread")
    assert len(all_sessions) == warm_workers.MAX_WARM_TURNS + 1
    assert len(set(all_sessions[: warm_workers.MAX_WARM_TURNS])) == 1
    assert all_sessions[warm_workers.MAX_WARM_TURNS] != all_sessions[0], (
        "Arm C must rotate to a fresh session after MAX_WARM_TURNS"
    )


def test_smart_mode_never_resurrects_paused_item(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decider: RecordingDecider,
) -> None:
    _enable_trial("warm_open_item_smart")
    config.save_rep_timezone("UTC")
    fake_openai.reply("Connected account reviewed privately.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)

    with closing(connect()) as db:
        _seed_item(db, account, "active-thread", goal_key="active-deal", monitoring="active")
        _seed_item(
            db,
            account,
            "paused-thread",
            goal_key="paused-deal",
            monitoring="paused",
            inactive_reason="User paused this deal.",
        )

    # Smart filter drops pure-ack noise on an active item without calling Jev or the LLM.
    _send_mail(fake_google, clock, account, "active-thread", "Re: Active", "Thanks!")
    assert quiet_for(0.8, lambda: len(fake_openai.requests) > 1), (
        "Smart filter must drop pure-ack noise on an active item"
    )
    assert len(decider.calls) == 0

    # Paused item MUST NOT pass-through (goes to Jev; when Jev says sleep, 0 wake-ups).
    decider.wake = False
    _send_mail(fake_google, clock, account, "paused-thread", "Re: Paused", "Any update on this?")
    until(lambda: len(decider.calls) == 1)
    assert quiet_for(0.8, lambda: len(fake_openai.requests) > 1), (
        "Paused item must never be pass-through woken"
    )


def test_handback_routes_through_jev_to_fresh_cold_session_or_drops_noise(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decider: RecordingDecider,
) -> None:
    _enable_trial("warm_open_item_smart")
    config.save_rep_timezone("UTC")
    fake_openai.reply("Connected account reviewed privately.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)

    with closing(connect()) as db:
        deal_a_id = _seed_item(db, account, "deal-a-thread")

    # Warm Turn 1 establishes session S1.
    fake_openai.reply("Tracked Deal A Turn 1.")
    _send_mail(
        fake_google, clock, account, "deal-a-thread", "Re: Deal A", "Sending signed PO tomorrow."
    )
    wait_calls(rpc, fake_openai, 2)
    _wait_all_done(rpc, 2)
    s1 = _sessions_for_thread("deal-a-thread")[0]

    # Turn 2 is an unrelated Deal B pivot: warm worker calls HandbackObservation.
    decider.wake = True
    fake_openai.reply(
        ToolCall(
            "HandbackObservation",
            {
                "reason": "Message is about separate Deal B security audit, not Deal A.",
                "new_topic_summary": "Urgent Deal B security questionnaire due Friday.",
                "also_relevant_to_current_item": False,
            },
        )
    )
    fake_openai.reply("Handed back Deal B; finishing quietly on Deal A.")
    # Fresh cold session spawned after Jev approves the handed-back Deal B observation:
    fake_openai.reply("Triaged Deal B in fresh session.")
    _send_mail(
        fake_google,
        clock,
        account,
        "deal-a-thread",
        "Re: Deal A",
        "Unrelated urgent request: can you fill out our Deal B security questionnaire by Friday?",
    )
    wait_calls(rpc, fake_openai, 5)
    _wait_all_done(rpc, 4)

    # Jev WAS called once for the handed-back observation, and Deal B got a FRESH cold session!
    assert len(decider.calls) == 1
    sessions_seen = _sessions_for_thread("deal-a-thread")
    assert len(sessions_seen) == 3
    assert sessions_seen[0] == s1
    assert sessions_seen[1] == s1
    assert sessions_seen[2] != s1, (
        "Handed-back Deal B must run in a fresh cold session, not Deal A's warm session"
    )

    # Verify the fresh cold session received the handback preamble referencing deal_a_id.
    cold_messages = conversation(fake_openai.requests[-1])
    assert any(deal_a_id in str(m.get("content", "")) for m in cold_messages)

    # Handing back off-topic noise: Jev sleeps it -> ZERO cold sessions spawned!
    decider.wake = False
    fake_openai.reply(
        ToolCall(
            "HandbackObservation",
            {
                "reason": "Off-topic social invitation unrelated to Deal A.",
                "new_topic_summary": "Casual happy hour FYI.",
                "also_relevant_to_current_item": False,
            },
        )
    )
    fake_openai.reply("Handed back off-topic FYI; finishing quietly.")
    _send_mail(
        fake_google,
        clock,
        account,
        "deal-a-thread",
        "Re: Deal A",
        "Totally unrelated FYI: our office trivia night is next month if anyone wants to swing by.",
    )
    wait_calls(rpc, fake_openai, 7)
    until(lambda: len(decider.calls) == 2)
    assert quiet_for(0.8, lambda: len(fake_openai.requests) > 7), (
        "Handed-back off-topic noise rejected by Jev must not spawn a cold session"
    )


def test_context_only_subscription_feeds_active_item_without_waking_or_resurrecting_paused(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decider: RecordingDecider,
) -> None:
    _enable_trial("warm_open_item_smart")
    config.save_rep_timezone("UTC")
    fake_openai.reply("Connected account reviewed privately.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)

    with closing(connect()) as db:
        active_id = _seed_item(db, account, "customer-thread", goal_key="active-order")
        paused_id = _seed_item(
            db,
            account,
            "paused-customer-thread",
            goal_key="paused-order",
            monitoring="paused",
            inactive_reason="User paused it.",
        )
        warm_workers.subscribe_context_source(
            db,
            active_id,
            warm_workers.ContextSource(
                source="mail.thread",
                connection_id=account,
                resource="warehouse-thread",
                label="Internal warehouse inventory updates",
            ),
            now=clock().timestamp(),
        )
        warm_workers.subscribe_context_source(
            db,
            paused_id,
            warm_workers.ContextSource(
                source="mail.thread",
                connection_id=account,
                resource="paused-secondary-thread",
                label="Paused secondary",
            ),
            now=clock().timestamp(),
        )

    # Secondary context update arrives: 0 LLM calls, 0 Jev calls, stored for next primary wake.
    _send_mail(
        fake_google,
        clock,
        account,
        "warehouse-thread",
        "SKU-42 inventory update",
        "SKU-42 stock dropped to 50 units; lead time is now 3 weeks.",
        sender="ops@contoso.com",
    )
    assert quiet_for(0.8, lambda: len(fake_openai.requests) > 1), (
        "Context-only update must not wake an LLM run"
    )
    assert len(decider.calls) == 0

    # Primary customer thread wakes up -> receives the context-only update inline!
    fake_openai.reply("Noted 50-unit stock constraint.")
    _send_mail(
        fake_google,
        clock,
        account,
        "customer-thread",
        "Re: Order",
        "Can we ship 80 units of SKU-42 next week?",
    )
    wait_calls(rpc, fake_openai, 2)
    _wait_all_done(rpc, 2)
    primary_msgs = json.dumps(conversation(fake_openai.requests[-1]))
    assert "SKU-42 stock dropped to 50 units" in primary_msgs
    assert "Context-only updates from subscribed secondary threads" in primary_msgs

    # Secondary thread for PAUSED item must NOT capture or wake anything.
    decider.wake = False
    _send_mail(
        fake_google,
        clock,
        account,
        "paused-secondary-thread",
        "Paused ops note",
        "Something happened on paused secondary.",
        sender="ops@contoso.com",
    )
    until(lambda: len(decider.calls) == 1)
    assert quiet_for(0.6, lambda: len(fake_openai.requests) > 2)
    with closing(connect()) as db:
        pending = db.execute(
            "SELECT COUNT(*) FROM open_item_context_updates WHERE item_id = ?", (paused_id,)
        ).fetchone()[0]
    assert pending == 0
