"""`atlas trace why`: for an email, what Atlas did with it. Each message a mail reader saw and
passed over says why (spam, the bin, Atlas's own send); a kept one names its Wake-up
and how it ended; an email with no record says what that means."""

import json
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths, trace_why
from atlas.store import connections, db, observations, runs
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_graph_events import ROUTE, configured, notification
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.google_data import Mail
from tests.trace_command_cases import atlas
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _atlas_sent(account: str) -> None:
    """Atlas's own send of `echo-thread-1`, as its approval records it."""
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


def _wake_up_ended() -> None:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        with closing(db.connect()) as database:
            if any(run.ending for run in runs.recent(database, trigger="event")):
                return
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_why_says_what_atlas_did_with_each_email(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    _atlas_sent(account)
    received = int(clock().timestamp() * 1000)
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "spam-thread",
            sender="Prize <win@lottery.example>",
            subject="You won",
            text="Claim it now.",
            received=received + 1,
            labels=("SPAM",),
        ),
        Mail(
            "bin-thread",
            sender="Old <old@vendor.example>",
            subject="Old invoice",
            text="An invoice the user binned.",
            received=received + 2,
            labels=("TRASH",),
        ),
        Mail(
            "echo-thread",
            sender="rep@acme.com",
            subject="Pilot terms",
            text="Atlas sent these pilot terms for the rep.",
            received=received + 3,
            labels=("SENT",),
        ),
        Mail(
            "customer-thread",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The buyer replied with the signed PO.",
            received=received + 4,
        ),
    )
    fake_openai.reply("The buyer sent the signed PO; nothing for the user yet.")
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    _wake_up_ended()

    def why(*asked: str) -> str:
        return atlas(isolated_home, "trace", "why", *asked)

    assert "passed over: in spam" in why("--from", "win@lottery.example")
    assert "passed over: in the bin" in why("--subject", "Old invoice")
    assert "passed over: Atlas's own send" in why("--subject", "Pilot terms")
    kept = why("--from", "buyer@customer.com")
    assert "kept: Pilot PO" in kept
    assert "(run " in kept
    assert "done, nothing: The buyer sent the signed PO; nothing for the user yet." in kept
    unknown = why("--from", "nobody@nowhere.example")
    assert unknown.startswith("No record of an email like that")
    assert "never reached Atlas's readers" in unknown


@pytest.mark.parametrize(
    ("folder", "draft", "said"),
    [
        ("junkemail", False, "passed over: in junk mail"),
        ("deleteditems", False, "passed over: in the bin"),
        ("inbox", True, "passed over: a draft"),
    ],
)
def test_why_says_outlook_passed_over_junk_the_bin_and_drafts(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    isolated_home: Path,
    folder: str,
    draft: bool,
    said: str,
) -> None:
    configured(rpc, browser, fake_microsoft, fake_openai)
    binding_path = paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")
    binding = json.loads(binding_path.read_text())
    binding.update(product="mail", resource="me/messages")
    binding_path.write_text(json.dumps(binding))
    fake_microsoft.answer(
        "GET",
        "/me/messages/left-mail",
        {
            "id": "left-mail",
            "parentFolderId": folder,
            "isDraft": draft,
            "conversationId": "left-thread",
            "subject": "Cheap watches",
            "from": {"emailAddress": {"address": "spam@outside.test", "name": "Spam"}},
            "receivedDateTime": "2026-10-09T15:00:00Z",
        },
    )

    receipt = browser.post(
        "/events/graph/" + ROUTE, json=notification(resource="me/messages/left-mail")
    )
    assert receipt.status_code == 202
    deadline = time.monotonic() + HANG_GUARD
    while said not in (answer := atlas(isolated_home, "trace", "why", "--from", "spam@outside")):
        assert time.monotonic() < deadline, answer
        time.sleep(0.1)
    assert "Cheap watches from spam@outside.test (microsoft mail)" in answer


def test_why_says_why_an_email_waited_was_fenced_or_was_dropped(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    # One Wake-up at a time and room for one more: the third email waits for the queue.
    paths.config_file().write_text("execution:\n  active_tasks: 1\n  queued_tasks: 2\n")
    hold = Hold()
    fake_openai.reply(hold, "The first email needed nothing.")
    received = int(clock().timestamp() * 1000)
    fake_google.mailbox("rep@acme.com").add(
        *(
            Mail(
                f"thread-{number}",
                sender=f"Buyer {number} <buyer{number}@customer.com>",
                subject=f"Order {number}",
                text="An order.",
                received=received + number,
            )
            for number in (1, 2, 3)
        )
    )
    gmail_tells_atlas(account, clock)
    hold.wait_reached()

    def why(sender: str) -> str:
        return atlas(isolated_home, "trace", "why", "--from", sender)

    def said(by: str, words: str) -> None:
        deadline = time.monotonic() + HANG_GUARD
        while words not in (answer := why(by)):
            assert time.monotonic() < deadline, answer
            time.sleep(0.1)

    buyers = [f"buyer{number}@customer.com" for number in (1, 2, 3)]
    try:
        deadline = time.monotonic() + HANG_GUARD
        while True:
            answers = {buyer: why(buyer) for buyer in buyers}
            waits = [buyer for buyer, answer in answers.items() if "queue is full" in answer]
            queued = [
                buyer
                for buyer, answer in answers.items()
                if "working: queued for its run" in answer
            ]
            if waits and queued:
                break
            assert time.monotonic() < deadline, answers
            time.sleep(0.1)
        [waiting], [admitted] = waits, queued
        assert "waiting: the task queue is full since" in answers[waiting]
        with closing(db.connect()) as database:
            connections.mark_needs_reconnect(
                database, connections.find_connection(database, account), "Google signed it out."
            )
        said(waiting, "waiting: the connection needs reconnecting; waiting until it is")
        with closing(db.connect()) as database:
            # Reconnected with other permissions: what was admitted under the old ones stops.
            connections.save_connection(
                database,
                provider="google",
                address="rep@acme.com",
                name="Rep",
                scopes=("https://www.googleapis.com/auth/gmail.readonly",),
                now=clock().timestamp(),
            )
    finally:
        hold.release()
    # The admitted one was stopped before it ran; the waiting one never became work, or was
    # admitted as room came and stopped the same way.
    said(admitted, "dropped: the connection's permissions changed")
    said(waiting, "the connection's permissions changed")


def test_a_day_of_proactivity_reads_in_order(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    isolated_home: Path,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "rep@acme.com")
    wait_calls(rpc, fake_openai, 1)
    received = int(clock().timestamp() * 1000)
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "spam-thread",
            sender="Prize <win@lottery.example>",
            subject="You won",
            text="Claim it now.",
            received=received,
            labels=("SPAM",),
        ),
        Mail(
            "customer-thread",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The buyer replied with the signed PO.",
            received=received + 1,
        ),
    )
    fake_openai.reply("The buyer sent the signed PO; nothing for the user yet.")
    gmail_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)
    _wake_up_ended()

    day = atlas(isolated_home, "trace", "proactive", "--since", clock.since()).splitlines()

    spam = next(n for n, line in enumerate(day) if "in spam" in line)
    kept = next(n for n, line in enumerate(day) if "kept: Pilot PO" in line)
    assert spam < kept
    assert "done, nothing: The buyer sent the signed PO" in day[kept]
    only_slack = atlas(
        isolated_home, "trace", "proactive", "--since", clock.since(), "--source", "slack"
    )
    assert "Pilot PO" not in only_slack and "in spam" not in only_slack


@pytest.mark.parametrize("source", tuple(observations.SOURCES_OF))
def test_why_and_the_day_answer_for_every_source_they_offer(source: str) -> None:
    # Live 2026-11-07 `atlas trace why --source round` crashed with KeyError 'round': a Round has
    # no receivers, so nothing was ever refused at its door.
    with closing(db.connect()) as database:
        assert trace_why.refusal_lines(database, source, 0) == []


def test_why_for_the_rounds_says_what_they_did(isolated_home: Path) -> None:
    assert "Traceback" not in atlas(isolated_home, "trace", "why", "--source", "round")
