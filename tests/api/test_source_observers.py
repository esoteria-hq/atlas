"""Connection bootstrap and detected mail changes enter the same private event investigation."""

import json
import time
from datetime import datetime, timedelta, tzinfo
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, mail_evidence
from atlas.integrations.mail_types import MailThread
from atlas.proactive.event_messages import FRESH_READ
from tests.api.conftest import Waits
from tests.api.google_accounts import connect_google
from tests.api.model_calls import deciding, wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.fakes import email_corpus
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD, until


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def gmail_tells_atlas(account: str, clock: MovableClock) -> None:
    from contextlib import closing

    from atlas.store import db, source_wakes

    with closing(db.connect()) as database:
        source_wakes.wake(database, account, "mail", clock().timestamp())


def test_a_new_mail_change_has_current_thread_context_before_open_items(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Customer PO arrived",
                "text": "The customer sent the PO; the next step is invoice preparation.",
                "category": "grow",
                "reason": "The PO advances a supported customer opportunity.",
                "open_item": an_open_item(),
            },
        )
    )
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "customer-thread",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The pilot PO is attached. Please prepare the invoice.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1 and cards[0]["task"]["status"] == "completed"
    request = str(fake_openai.requests[-1]["input"])
    assert "The pilot PO is attached. Please prepare the invoice." in request
    assert "The pilot PO is attached." in request[request.index(FRESH_READ) :]
    assert cards[0]["origin"]["kind"] == "event"
    assert cards[0]["category"] == "grow"
    assert rpc.call("session.list")["sessions"] == []
    health = rpc.call("source.list")["connections"]
    mail = next(entry for entry in health if entry["product"] == "Gmail")
    assert mail["state"] == "none"
    assert mail["reason"].startswith("Gmail doesn't tell Atlas of new mail")
    assert mail["last_observed_at"] is not None
    calendar = next(entry for entry in health if entry["product"] == "Calendar")
    assert calendar["state"] == "none"


def test_the_users_unsent_draft_in_a_changed_thread_reads_as_a_draft(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    fake_openai.reply("Nothing to do.")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "pricing",
            sender="Olivia <olivia@buyer.com>",
            subject="Pricing",
            text="Can you do 10% off?",
            received=int(clock().timestamp() * 1000),
        ),
        Mail(
            "pricing",
            sender="rep@acme.com",
            to="olivia@buyer.com",
            subject="Re: Pricing",
            text="8% is the best we can do.",
            received=int(clock().timestamp() * 1000) + 1,
            labels=("DRAFT",),
        ),
    )
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)

    request = str(fake_openai.requests[-1]["input"])
    read = request[request.index(FRESH_READ) :]
    drafted = read.index("8% is the best we can do.")
    its_fields = read[read.rindex('"message_id"', 0, drafted) : drafted]
    assert "Unsent draft, saved in the user" in its_fields
    asked = read.index("Can you do 10% off?")
    assert "Unsent draft" not in read[read.rindex('"message_id"', 0, asked) : asked]


def test_a_changed_threads_times_are_on_the_users_clock(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    fake_openai.reply("Nothing to do.")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "accepted",
            sender="buyer@acme.com",
            subject="ACME-17 accepted",
            text="Approved. Proceed.",
            date="Tue, 03 Nov 2026 07:41:46 +0000",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)

    request = str(fake_openai.requests[-1]["input"])
    first_look, fresh = request[: request.index(FRESH_READ)], request[request.index(FRESH_READ) :]
    for read in (first_look, fresh):
        assert "2026-11-03T13:11:46+05:30" in read
        assert "Asia/Kolkata" in read
    assert "07:41:46" not in request


def test_an_invitations_event_is_read_from_its_calendar_part_when_it_wakes_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    config.save_rep_timezone("Asia/Kolkata")
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rowan@example.com")
    wait_calls(rpc, fake_openai, 1)
    fake_openai.reply("Nothing to do.")
    fake_google.mailbox("rowan@example.com").add(
        Mail.from_raw(
            "catch-up",
            email_corpus.raw("calendar-invite-updated"),
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)

    request = json.dumps(fake_openai.requests[-1]["input"])
    fresh = request[request.index(FRESH_READ) :]
    for said in ('"kind\\": \\"updated invitation', "2026-10-20T21:30:00+05:30", "12:00:00-04:00"):
        assert said in request[: request.index(FRESH_READ)] and said in fresh


def test_an_email_with_a_logo_inside_its_html_wakes_atlas_with_its_words(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rowan@example.com")
    wait_calls(rpc, fake_openai, 1)
    fake_openai.reply("Nothing to do.")
    fake_google.mailbox("rowan@example.com").add(
        Mail.from_raw(
            "onboarding-form",
            email_corpus.raw("outlook-reply-logo-disclaimer"),
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)

    request = str(fake_openai.requests[-1]["input"])
    fresh = request[request.index(FRESH_READ) :]
    assert "Procurement has signed off on the pricing" in fresh
    assert "cid:image001.png" not in request and "MsoNormal" not in request
    mail = next(e for e in rpc.call("source.list")["connections"] if e["product"] == "Gmail")
    assert mail["last_observed_at"] is not None


def test_an_email_atlas_cant_record_is_set_aside_once_and_the_rest_wake_atlas(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)
    tried: list[str] = []
    whole = mail_evidence.whole

    def breaks_one(
        thread: MailThread, *, account: str, zone: tzinfo | None, now: datetime
    ) -> dict[str, object]:
        kept = whole(thread, account=account, zone=zone, now=now)
        if thread.thread_id == "broken":
            tried.append(thread.thread_id)
            return {**kept, "inside": b"\x89PNG"}
        return kept

    monkeypatch.setattr(mail_evidence, "whole", breaks_one)
    fake_openai.reply("Nothing to do.")
    received = int(clock().timestamp() * 1000)
    fake_google.mailbox("dana@acme.com").add(
        Mail("broken", sender="a@vendor.com", subject="Hello", text="Hi.", received=received),
        Mail(
            "customer-thread",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The pilot PO is attached. Please prepare the invoice.",
            received=received + 1,
        ),
    )
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    assert "Please prepare the invoice." in str(fake_openai.requests[-1]["input"])

    fake_openai.reply("Nothing to do.")
    fake_google.mailbox("dana@acme.com").add(
        Mail(
            "renewal",
            sender="Customer <buyer@customer.com>",
            subject="Renewal",
            text="Can we talk renewal next week?",
            received=received + 2,
        )
    )
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 3)
    assert "Can we talk renewal next week?" in str(fake_openai.requests[-1]["input"])
    assert tried == ["broken"], "the email set aside is read once, never again on later checks"


def test_an_email_whose_read_is_cut_off_mid_check_wakes_atlas_on_the_next_check(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import closing

    from atlas.authority import AuthorityChanged
    from atlas.connections import mail
    from atlas.store import db, passed_over

    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "dana@acme.com")
    wait_calls(rpc, fake_openai, 1)
    tried: list[str] = []
    read_thread = mail.read_thread

    async def cut_off_once(reach: Any, thread_id: str) -> MailThread:
        tried.append(thread_id)
        if len(tried) == 1:
            raise AuthorityChanged("The selected connection changed or this work was stopped.")
        return await read_thread(reach, thread_id)

    monkeypatch.setattr(mail, "read_thread", cut_off_once)
    fake_openai.reply("Nothing to do.")
    fake_google.mailbox("dana@acme.com").add(
        Mail(
            "pilot-po",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The pilot PO is attached. Please prepare the invoice.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)

    def check_ended() -> tuple[bool, list[passed_over.Recorded]]:
        with closing(db.connect()) as database:
            failed = database.execute(
                "SELECT 1 FROM source_positions WHERE connection_id=? AND product='mail' "
                "AND problem IS NOT NULL",
                (account,),
            ).fetchone()
            return failed is not None, passed_over.matching(database, title="Pilot PO")

    deadline = time.monotonic() + HANG_GUARD
    while not any(check_ended()):
        assert time.monotonic() < deadline, tried
        time.sleep(0.02)
    assert check_ended()[1] == [], "an email whose read was cut off is not passed over"

    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    assert "Please prepare the invoice." in str(fake_openai.requests[-1]["input"])
    assert tried[:2] == ["pilot-po", "pilot-po"]


def test_a_message_atlas_sent_is_not_a_new_mail_event(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from contextlib import closing

    from atlas.store import db

    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    with closing(db.connect()) as database:
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s-echo', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        database.execute(
            "INSERT INTO approvals (id, session_id, tool_call_id, connection_id, account, kind,"
            " payload, summary, status, result_id, created_at) VALUES ('echo', 's-echo',"
            " 'call-echo', ?, 'rep@acme.com', 'email.send', '{}', 'Email to the buyer', 'sent',"
            " 'echo-thread-1', 1.0)",
            (account,),
        )
        database.commit()
    received = int(clock().timestamp() * 1000)
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "echo-thread",
            sender="rep@acme.com",
            subject="Pilot terms",
            text="Atlas sent these pilot terms for the rep.",
            received=received,
            labels=("SENT",),
        ),
        Mail(
            "customer-thread",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The buyer replied with the signed PO.",
            received=received + 1,
        ),
    )
    fake_openai.reply("Read the buyer's PO quietly.")
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    time.sleep(1)
    assert len(fake_openai.requests) == 2
    assert "signed PO" in str(fake_openai.requests[1]["input"])
    assert not any("Atlas sent these pilot terms" in str(r["input"]) for r in fake_openai.requests)


def test_adding_a_removed_account_again_reviews_only_the_mail_since_it_was_covered(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from contextlib import closing

    from atlas.store import db

    fake_openai.reply("Connected account reviewed privately; no useful result.")
    first = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    rpc.call("connection.remove", {"connection_id": first})
    clock.now += timedelta(minutes=5)
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "gap-thread",
            sender="Customer <buyer@customer.com>",
            subject="PO while disconnected",
            text="The buyer sent the PO while Atlas was disconnected.",
            received=int(clock().timestamp() * 1000),
        )
    )
    clock.now += timedelta(minutes=1)
    fake_openai.reply("Read the missed PO quietly.")
    again = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 2)
    time.sleep(1)
    assert len(fake_openai.requests) == 2
    assert "sent the PO while Atlas was disconnected" in str(fake_openai.requests[1]["input"])
    with closing(db.connect()) as database:
        reviews = database.execute(
            "SELECT count(*) FROM proactive_observations "
            "WHERE source='connection.ready' AND connection_id=?",
            (again,),
        ).fetchone()[0]
    assert again != first and reviews == 0


def test_a_new_connections_assessment_finishes_quietly_unless_the_user_must_act(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    fake_openai.reply("Nothing here needs the user.")
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)

    told = str(fake_openai.requests[0]["input"])
    assert "connection.ready" in told
    assert "whether anything there needs the user now" in told
    assert "otherwise finish quietly" in told
    assert "relevant available history" not in told


def test_removed_connection_cannot_admit_a_bootstrap_that_was_still_reading(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> None:
    from tests.fakes.fake_openai import Hold

    hold = Hold()
    fake_google.slow_gmail(hold)
    identifier = connect_google(rpc, browser, fake_google, "removed@acme.com")
    hold.wait_reached()
    rpc.call("connection.remove", {"connection_id": identifier})
    hold.release()
    time.sleep(0.8)
    assert fake_google.gmail_reads("removed@acme.com") == []
    assert fake_openai.requests == []
    assert rpc.call("execution.list")["cards"] == []


def test_removing_a_connection_cancels_a_bootstrap_provider_retry(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    waits: Waits,
) -> None:
    from tests.fakes.fake_openai import Hold

    pause = Hold()
    waits.hold = pause
    fake_google.busy_gmail("retry@acme.com", 1)
    identifier = connect_google(rpc, browser, fake_google, "retry@acme.com")
    pause.wait_reached()
    reads = sum(request.url.host == "gmail.googleapis.com" for request in fake_google.requests)
    try:
        rpc.call("connection.remove", {"connection_id": identifier})
    finally:
        pause.release()
    time.sleep(1)
    assert (
        sum(request.url.host == "gmail.googleapis.com" for request in fake_google.requests) == reads
    )
    assert fake_openai.requests == []
    assert rpc.call("execution.list")["cards"] == []


def test_expired_mail_history_catches_up_once_and_does_not_replay_on_the_next_notice(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("Connection review is quiet.")
    account = connect_google(rpc, browser, fake_google, "catchup@acme.com")
    wait_calls(rpc, fake_openai, 1)
    box = fake_google.mailbox("catchup@acme.com")
    box.forget_history()
    box.add(
        Mail(
            "overdue",
            sender="buyer@acme.com",
            subject="PO overdue",
            text="Please send the PO.",
            received=int(clock().timestamp() * 1000),
        )
    )
    fake_openai.reply("Read the recovered conversation; nothing to communicate yet.")
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    assert "Please send the PO." in str(fake_openai.requests[-1]["input"])
    reads = len(fake_google.requests)
    gmail_tells_atlas(account, clock)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_google.requests) == reads:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(0.15)
    assert len(fake_openai.requests) == 2
    assert rpc.call("execution.list")["cards"] == []


def test_a_backlogged_mail_event_refreshes_the_thread_when_atlas_can_execute(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from atlas import paths
    from tests.fakes.fake_openai import Hold

    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    hold = Hold()
    fake_openai.reply(hold, "Account review finished quietly.")
    account = connect_google(rpc, browser, fake_google, "queued@acme.com")
    hold.wait_reached()
    box = fake_google.mailbox("queued@acme.com")
    box.add(
        Mail(
            "payment",
            sender="buyer@acme.com",
            subject="Invoice",
            text="Invoice payment is pending.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        "payment" in str(request.url) for request in fake_google.gmail_reads("queued@acme.com")
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    box.add(
        Mail(
            "payment",
            sender="buyer@acme.com",
            subject="Invoice paid",
            text="Payment has now arrived. Do not send a collection email.",
            received=int(clock().timestamp() * 1000),
        )
    )
    fake_openai.reply("Current payment confirmed; no collection card.")
    hold.release()
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    current = str(fake_openai.requests[-1]["input"])
    assert FRESH_READ in current
    assert "Payment has now arrived" in current
    assert rpc.call("execution.list")["cards"] == []


def test_answer_after_a_day_still_refreshes_the_waiting_mail_conversation(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("Connection assessed quietly.")
    account = connect_google(rpc, browser, fake_google, "waiting@acme.com")
    deadline = time.monotonic() + HANG_GUARD
    while not fake_openai.requests:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    fake_google.mailbox("waiting@acme.com").add(
        Mail(
            "pricing",
            sender="buyer@acme.com",
            subject="Pilot pricing",
            text="Please prepare pilot pricing for 12 seats.",
            received=int(clock().timestamp() * 1000),
        )
    )
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "Which pricing should I use?",
                        "options": ["Standard", "Custom"],
                    }
                ],
            },
        )
    )
    gmail_tells_atlas(account, clock)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    task = cards[0]["task"]
    question = rpc.call("task.questions", {"task_id": task["id"]})
    assert rpc.call(
        "execution.attention",
        {"task_id": task["id"], "action": "not_now", "question_id": question["question_id"]},
    )["accepted"]
    clock.now += timedelta(hours=25)
    gmail_tells_atlas(account, clock)
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        (entry["last_observed_at"] or 0) >= clock().timestamp()
        for entry in rpc.call("source.list")["connections"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(0.6)
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Pilot pricing prepared",
                "text": "The standard pricing is ready to review.",
                "category": "grow",
                "reason": "The proposal can advance the customer conversation.",
                "open_item": an_open_item(),
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {
            "task_id": task["id"],
            "question_id": question["question_id"],
            "text": "Use standard pricing.",
        },
    )["accepted"]
    deadline = time.monotonic() + HANG_GUARD
    while (
        rpc.call("execution.get", {"task_id": task["id"]})["card"]["task"]["status"] != "completed"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "Please prepare pilot pricing for 12 seats" in str(fake_openai.requests[-1]["input"])
    assert rpc.call("session.list")["sessions"] == []


def _admitted(source: str) -> bool:
    from contextlib import closing

    from atlas.store import db

    with closing(db.connect()) as database:
        return (
            database.execute(
                "SELECT 1 FROM proactive_observations WHERE source=? AND admitted=1", (source,)
            ).fetchone()
            is not None
        )


@pytest.mark.parametrize("boundary", ["read", "retry"])
def test_removal_during_event_context_read_prevents_atlas_from_receiving_the_source(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    waits: Waits,
    boundary: str,
) -> None:
    from atlas import paths
    from tests.fakes.fake_openai import Hold

    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    review, read = Hold(), Hold()
    fake_openai.reply(review, "Account review finished quietly.")
    identifier = connect_google(rpc, browser, fake_google, "revoked@acme.com")
    review.wait_reached()
    fake_google.mailbox("revoked@acme.com").add(
        Mail(
            "confidential",
            sender="buyer@acme.com",
            subject="Private pricing",
            text="Confidential pricing after permission removal must not reach Atlas.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(identifier, clock)
    until(lambda: _admitted("mail.changed"))
    if boundary == "read":
        fake_google.slow_gmail(read)
    else:
        fake_google.busy_gmail("revoked@acme.com", 1)
        waits.hold = read
    fake_openai.reply("This removed source must not be investigated.")
    try:
        review.release()
        read.wait_reached()
        reads = sum(request.url.host == "gmail.googleapis.com" for request in fake_google.requests)
        rpc.call("connection.remove", {"connection_id": identifier})
    finally:
        review.release()
        read.release()
    until(
        lambda: (
            not deciding()
            and not any(t["status"] in {"ready", "running"} for t in rpc.call("task.list")["tasks"])
        )
    )
    assert len(fake_openai.requests) == 1
    assert rpc.call("execution.list")["cards"] == []
    if boundary == "retry":
        assert (
            sum(request.url.host == "gmail.googleapis.com" for request in fake_google.requests)
            == reads
        )


def test_dedup_item_versions_do_not_pin_source_observer_wait_to_half_a_second(
    database_in_memory: Any,
) -> None:
    from atlas.api import google_observers, source_observers
    from atlas.store import connections, source_positions

    now = 1_800_000_000.0
    conn_id = connections.save_connection(
        database_in_memory,
        provider="google",
        address="rep@acme.com",
        name="Rep",
        scopes=("https://www.googleapis.com/auth/gmail.readonly",),
        now=now,
    ).id
    source_positions.save(
        database_in_memory, conn_id, "mail", "100", None, now, again_at=now + 180.0
    )
    google_observers._keep_versions(
        database_in_memory,
        conn_id,
        ["google:untold:calendar:primary:item:ev-1"],
        "1:hash",
        now - 300.0,
    )

    saved = source_positions.find(
        database_in_memory, conn_id, "google:untold:calendar:primary:item:ev-1"
    )
    assert saved is not None
    assert saved.next_at == source_positions.UNTIL_WOKEN
    assert (
        source_observers._next_produce_wait(database_in_memory, now) > source_observers.LOOK_EVERY
    )


@pytest.mark.anyio
async def test_a_crashing_promise_observer_does_not_orphan_account_observation(
    database_in_memory: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    from types import SimpleNamespace

    from atlas.api import source_observers
    from atlas.store import connections

    monkeypatch.setattr(source_observers, "LOOK_EVERY", 0.01)
    monkeypatch.setattr(
        connections,
        "list_connections",
        lambda _db: [SimpleNamespace(id="conn-1")],
    )

    async def crashing_promises(_using: Any) -> None:
        raise RuntimeError("broken promise")

    in_flight = 0
    max_in_flight = 0
    finished = 0
    second_done = asyncio.Event()

    async def slow_observe(*_args: Any, **_kwargs: Any) -> None:
        nonlocal in_flight, max_in_flight, finished
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        try:
            await asyncio.sleep(0.05)
        finally:
            in_flight -= 1
            finished += 1
            if finished >= 2:
                second_done.set()

    monkeypatch.setattr(source_observers, "receive_promises", crashing_promises)
    monkeypatch.setattr(source_observers, "_observe_account", slow_observe)

    using = SimpleNamespace(database=database_in_memory, clock=lambda: datetime.now())
    runner = asyncio.create_task(source_observers._produce(using, None))  # type: ignore[arg-type]
    try:
        await asyncio.wait_for(second_done.wait(), timeout=2.0)
    finally:
        runner.cancel()
        await asyncio.gather(runner, return_exceptions=True)

    assert max_in_flight == 1
