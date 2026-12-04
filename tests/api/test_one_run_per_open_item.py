"""One run per Open item at a time (.scratch/one-inbox/issues/01-one-run-per-open-item.md):
however Atlas's own work on one Open item starts, only one of its tasks runs at a time, and the
next is held at pickup until that run ends. A change whose source an open item already cites is
that item's from its admission; two changes on one thread still go one after another; work on
different items, and the user's chat, never wait. A run holds every item it reaches (reads,
withdraws a card of, writes), so work it wakes waits for it, and a run that reaches an item
another run is working on waits for that run (live 2026-11-14, runs A, B, E and F); so does one
that drafts on a thread another run is working (live 2026-11-15, `-69140`)."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import open_items, tasks
from atlas.store.db import connect
from tests.api.card_drafts import a_draft_by
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.waits import until

type Body = dict[str, Any]

DANA = "Pilot order form"
SIGNED = "Completed: Northwind pilot order form"
ORDER_FORM: Body = {
    "action": "add",
    "goal_key": "northwind-order-form",
    "text": "Dana wants the signed pilot order form by Friday.",
    "done_when": "Dana has the signed order form.",
    "next": "Reply to Dana with the signed form.",
    "waiting_on": "user",
    "check_at": 4102444800,
    "evidence": "Dana asked for the signed order form by Friday.",
}


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round or brief to do.
    return MovableClock(datetime(2026, 10, 9, 3, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {
        "run_briefs": False,
        "observe_sources": True,
        "decider": FakeTypeSafe(yes={"buyer": 0.6}),
    }


def connected(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
) -> str:
    """Google connected and its first review done: the account."""
    config.save_rep_timezone("UTC")
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)
    return account


def an_item_citing(account: str, *threads: str) -> str:
    """An open item about the Northwind pilot, citing these email threads, by id."""
    with closing(connect()) as database:
        return open_items.add(
            database,
            {
                "goal_key": "northwind-pilot",
                "text": "Northwind's pilot order form is out for signature.",
                "done_when": "The pilot kickoff is booked.",
                "next": "Book the kickoff once the form is signed.",
                "waiting_on": "them",
                "check_at": 4102444800,
                "source_refs": [
                    {"source": "mail.thread", "connection_id": account, "resource": thread}
                    for thread in threads
                ],
            },
            evidence="Dana sent the order form for signature.",
            task_id="",
            now=time.time(),
        ).id


def arrives(
    fake_google: FakeGoogle, clock: MovableClock, account: str, thread: str, subject: str
) -> None:
    fake_google.mailbox("user@acme.com").add(
        Mail(
            thread,
            sender="Dana <dana@northwind.io>",
            subject=subject,
            text=f"{subject}. Let me know what happens next.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)


def about(subject: str) -> Callable[[Body], bool]:
    """A request of the Wake-up the email with this subject started."""

    def matches(body: Body) -> bool:
        said = conversation(body)
        return bool(said) and subject in str(said[0].get("content", ""))

    return matches


def requests_of(fake_openai: FakeOpenAI, subject: str) -> list[int]:
    return [n for n, body in enumerate(fake_openai.requests) if about(subject)(body)]


def settled_requests(fake_openai: FakeOpenAI, subject: str) -> list[int]:
    """Requests after the engine has had a chance to take up every due run."""
    assert fake_openai.settle is not None
    fake_openai.settle()
    return requests_of(fake_openai, subject)


def wake_ups_on(thread: str) -> list[tuple[str, str | None]]:
    """The status of each task an email on `thread` started, oldest first, with its card's Open
    item."""
    with closing(connect()) as database:
        return [
            (str(row[0]), row[1])
            for row in database.execute(
                "SELECT t.status,c.open_item_id FROM proactive_observations o "
                "JOIN tasks t ON t.id=o.task_id JOIN execution_cards c ON c.task_id=t.id "
                "WHERE json_extract(o.context_json,'$.message.thread_id')=? "
                "ORDER BY o.received_at,o.rowid",
                (thread,),
            )
        ]


def wake_up_on(thread: str) -> tuple[str, str | None] | None:
    """The status of the task the first email on `thread` started, and its card's Open item."""
    found = wake_ups_on(thread)
    return found[0] if found else None


def test_an_email_and_a_docusign_email_on_one_open_item_run_one_after_another(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    item = an_item_citing(account, "dana-thread", "docusign-thread")
    dana = Hold()
    fake_openai.reply(dana, "Dana's email is read.", when=about(DANA))
    fake_openai.reply("The signed form is read.", when=about(SIGNED))

    arrives(fake_google, clock, account, "dana-thread", DANA)
    dana.wait_reached()
    try:
        arrives(fake_google, clock, account, "docusign-thread", SIGNED)
        assert until(lambda: wake_up_on("docusign-thread")) == ("ready", item)
        assert not settled_requests(fake_openai, SIGNED)
    finally:
        dana.release()

    until(lambda: requests_of(fake_openai, SIGNED))
    assert wake_up_on("dana-thread") == ("completed", item)
    assert max(requests_of(fake_openai, DANA)) < min(requests_of(fake_openai, SIGNED))


def test_two_emails_on_one_thread_run_one_after_another(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    first = Hold()
    fake_openai.reply(first, "Dana's email is read.", when=about(DANA))
    fake_openai.reply("The signed form is read.", when=about(SIGNED))

    arrives(fake_google, clock, account, "dana-thread", DANA)
    first.wait_reached()
    try:
        arrives(fake_google, clock, account, "dana-thread", SIGNED)
        until(lambda: len(wake_ups_on("dana-thread")) == 2)
        assert not settled_requests(fake_openai, SIGNED)
        assert wake_ups_on("dana-thread") == [("running", None), ("ready", None)]
    finally:
        first.release()

    signed = until(lambda: requests_of(fake_openai, SIGNED))
    # The second one's first look reads the whole thread, the first email in it.
    dana = set(requests_of(fake_openai, DANA)) - set(signed)
    assert max(dana) < min(signed)


def test_work_on_different_open_items_runs_side_by_side(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    an_item_citing(account, "dana-thread")
    first, second = Hold(), Hold()
    fake_openai.reply(first, "Dana's email is read.", when=about(DANA))
    fake_openai.reply(second, "The other email is read.", when=about(SIGNED))

    arrives(fake_google, clock, account, "dana-thread", DANA)
    first.wait_reached()
    try:
        arrives(fake_google, clock, account, "globex-thread", SIGNED)
        second.wait_reached()
    finally:
        first.release()
        second.release()


def output_of(fake_openai: FakeOpenAI, call_id: str) -> Body:
    """What the call `call_id` gave the model, once a request carries it."""
    return json.loads(
        until(
            lambda: next(
                (
                    part["output"]
                    for request in fake_openai.requests
                    for part in conversation(request)
                    if part.get("call_id") == call_id and part["type"] == "function_call_output"
                ),
                None,
            )
        )
    )


def waiting_on_a_draft(thread: str) -> str:
    """The first Wake-up on `thread`, done, now waiting on a reply to Dana it drafted: the
    draft's approval id."""
    with closing(connect()) as database:
        [task_id] = database.execute(
            "SELECT o.task_id FROM proactive_observations o "
            "WHERE json_extract(o.context_json,'$.message.thread_id')=? "
            "ORDER BY o.received_at,o.rowid LIMIT 1",
            (thread,),
        ).fetchone()
        work = tasks.find(database, task_id)
        assert work is not None
        draft = a_draft_by(
            database, work, "dana@northwind.io", "Re: " + DANA, "Hi Dana,", time.time()
        )
        database.commit()
    return draft


def test_a_withdrawn_draft_wakes_its_work_only_once_the_withdrawing_run_ends(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    item = an_item_citing(account, "dana-thread")
    fake_openai.reply("Dana's email is read; a reply is drafted.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    assert until(lambda: wake_up_on("dana-thread") == ("completed", item))
    draft = waiting_on_a_draft("dana-thread")
    withdrawing = {
        "action": "withdraw_card",
        "id": item,
        "card": draft,
        "reason": "DocuSign says Dana already signed the order form.",
    }
    signed = Hold()
    fake_openai.reply(
        ToolCall("UpdateOpenItems", {"action": "read", "id": item}), when=about(SIGNED)
    )
    fake_openai.reply(
        ToolCall("UpdateOpenItems", withdrawing, call_id="withdraw"), when=about(SIGNED)
    )
    fake_openai.reply(signed, "The signed form is read; Dana gets a new reply.", when=about(SIGNED))
    fake_openai.reply("Carried on without the withdrawn draft.", when=about(DANA))

    arrives(fake_google, clock, account, "docusign-thread", SIGNED)
    signed.wait_reached()
    try:
        assert output_of(fake_openai, "withdraw").get("withdrawn") is True
        before = len(requests_of(fake_openai, DANA))
        assert len(settled_requests(fake_openai, DANA)) == before, (
            "the draft's work carried on while the run that withdrew it was still working"
        )
        assert wake_up_on("dana-thread") == ("ready", item)
    finally:
        signed.release()

    resumed = until(lambda: requests_of(fake_openai, DANA)[before:])
    assert max(requests_of(fake_openai, SIGNED)) < min(resumed)


def test_a_second_emails_run_waits_once_it_reaches_the_item_the_first_is_working_on(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    dana = Hold()
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(ORDER_FORM)), when=about(DANA))
    fake_openai.reply(dana, "Dana's email is read; a reply is drafted.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    dana.wait_reached()
    try:
        item = only_open_item()
        fake_openai.reply(
            ToolCall("UpdateOpenItems", {"action": "read", "id": item}, call_id="reached"),
            when=about(SIGNED),
        )
        fake_openai.reply("The signed form is read; it joins Dana's item.", when=about(SIGNED))
        arrives(fake_google, clock, account, "docusign-thread", SIGNED)
        until(lambda: requests_of(fake_openai, SIGNED))
        assert len(settled_requests(fake_openai, SIGNED)) == 1, (
            "the second email's run carried on beside the run working its item"
        )
        assert until(lambda: wake_up_on("docusign-thread") == ("ready", None))
    finally:
        dana.release()

    carried_on = until(lambda: requests_of(fake_openai, SIGNED)[1:])
    assert max(requests_of(fake_openai, DANA)) < min(carried_on)
    assert "error" in output_of(fake_openai, "reached")


def test_a_second_emails_run_waits_before_it_drafts_on_the_thread_the_first_is_working(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    dana = Hold()
    fake_openai.reply(dana, "Dana's email is read; a reply is drafted.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    dana.wait_reached()
    try:
        fake_openai.reply(a_reply_on("dana-thread"), when=about(SIGNED))
        fake_openai.reply("The signed form is read.", when=about(SIGNED))
        arrives(fake_google, clock, account, "docusign-thread", SIGNED)
        until(lambda: requests_of(fake_openai, SIGNED))
        assert len(settled_requests(fake_openai, SIGNED)) == 1, (
            "the second email's run drafted on the thread the first email's run was working"
        )
        assert rpc.call("approval.list")["cards"] == []
        assert until(lambda: wake_up_on("docusign-thread") == ("ready", None))
    finally:
        dana.release()

    carried_on = until(lambda: requests_of(fake_openai, SIGNED)[1:])
    assert max(requests_of(fake_openai, DANA)) < min(carried_on)
    said = output_of(fake_openai, "reply")
    assert "dana-thread" in said["error"], said


def test_a_thread_a_run_drafted_on_holds_the_next_email_on_it_until_that_run_ends(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    kickoff = "Kickoff for the pilot"
    fake_openai.reply("Dana's email is read.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    assert until(lambda: wake_up_on("dana-thread") == ("completed", None))
    signed = Hold()
    fake_openai.reply(a_reply_on("dana-thread"), when=about(SIGNED))
    fake_openai.reply(signed, "The signed form is read; Dana has a reply.", when=about(SIGNED))
    fake_openai.reply("Dana's kickoff email is read.", when=about(kickoff))

    arrives(fake_google, clock, account, "docusign-thread", SIGNED)
    signed.wait_reached()
    try:
        assert until(lambda: len(rpc.call("approval.list")["cards"]) == 1)
        arrives(fake_google, clock, account, "dana-thread", kickoff)
        until(lambda: len(wake_ups_on("dana-thread")) == 2)
        assert not settled_requests(fake_openai, kickoff), (
            "a new email on the thread a run drafted on ran beside that run"
        )
        assert wake_ups_on("dana-thread")[1] == ("ready", None)
    finally:
        signed.release()

    assert max(requests_of(fake_openai, SIGNED)) < min(
        until(lambda: requests_of(fake_openai, kickoff))
    )


def test_a_run_waiting_on_a_busy_model_still_holds_its_thread(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    fake_openai.fail(503, when=about(DANA))
    fake_openai.reply("Dana's email is read.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    assert until(lambda: wake_up_on("dana-thread") == ("waiting", None))
    fake_openai.reply(a_reply_on("dana-thread"), when=about(SIGNED))
    fake_openai.reply("The signed form is read.", when=about(SIGNED))

    arrives(fake_google, clock, account, "docusign-thread", SIGNED)
    until(lambda: requests_of(fake_openai, SIGNED))
    assert len(settled_requests(fake_openai, SIGNED)) == 1, (
        "the second email's run drafted on the thread of work waiting on a busy model"
    )
    assert rpc.call("approval.list")["cards"] == []

    clock.now += timedelta(seconds=6)
    retried = until(lambda: requests_of(fake_openai, DANA)[1:])
    carried_on = until(lambda: requests_of(fake_openai, SIGNED)[1:])
    assert max(retried) < min(carried_on), (
        "the second email's run carried on before the busy model's retry of the run it waited for"
    )


def a_reply_on(thread: str, call_id: str = "reply") -> ToolCall:
    """A Wake-up's draft of a reply on the email thread `thread`, made through the tool catalog."""
    reply = {
        "platform": "email",
        "account": "user@acme.com",
        "thread_id": thread,
        "body": "Hi Dana, the signed order form is in DocuSign.",
    }
    return ToolCall(
        "CallDynamicTool",
        {"namespace": "atlas", "toolName": "DraftExternalMessage", "arguments": reply},
        call_id=call_id,
    )


def test_a_second_emails_run_waits_once_its_new_item_turns_out_to_be_the_first_runs(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    on_danas_thread = {
        **ORDER_FORM,
        "source_refs": [
            {"source": "mail.thread", "connection_id": account, "resource": "dana-thread"}
        ],
    }
    dana = Hold()
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(on_danas_thread)), when=about(DANA))
    fake_openai.reply(dana, "Dana's email is read; a reply is drafted.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    dana.wait_reached()
    try:
        item = only_open_item()
        fake_openai.reply(
            ToolCall(
                "UpdateOpenItems",
                file_call({**on_danas_thread, "goal_key": "northwind-signed"}),
                call_id="second",
            ),
            when=about(SIGNED),
        )
        fake_openai.reply("The signed form is read; it joins Dana's item.", when=about(SIGNED))
        arrives(fake_google, clock, account, "docusign-thread", SIGNED)
        until(lambda: requests_of(fake_openai, SIGNED))
        assert len(settled_requests(fake_openai, SIGNED)) == 1, (
            "the second email's run carried on beside the run working the item it found"
        )
    finally:
        dana.release()

    carried_on = until(lambda: requests_of(fake_openai, SIGNED)[1:])
    assert max(requests_of(fake_openai, DANA)) < min(carried_on)
    said = output_of(fake_openai, "second")
    assert f"working on Open item {item}" in said["error"], said


def test_the_users_chat_reads_an_item_a_wake_up_is_working_on_without_waiting(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    dana = Hold()
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(ORDER_FORM)), when=about(DANA))
    fake_openai.reply(dana, "Dana's email is read.", when=about(DANA))
    arrives(fake_google, clock, account, "dana-thread", DANA)
    dana.wait_reached()
    try:
        item = only_open_item()
        session = rpc.call("session.create")["session_id"]
        read = perform(fake_openai, rpc, session, {"action": "read", "id": item})
        assert read.get("id") == item, read
    finally:
        dana.release()


def only_open_item() -> str:
    with closing(connect()) as database:
        [item] = open_items.open_now(database)
    return item.id


def test_the_users_chat_never_waits_behind_atlas_own_work(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai)
    an_item_citing(account, "dana-thread")
    working = Hold()
    asked = "When is Northwind's kickoff?"
    fake_openai.reply(working, "Dana's email is read.", when=about(DANA))
    fake_openai.reply("The kickoff can be Friday.", when=about(asked))

    arrives(fake_google, clock, account, "dana-thread", DANA)
    working.wait_reached()
    try:
        rpc.submit(rpc.call("session.create")["session_id"], asked)
        assert requests_of(fake_openai, asked)
    finally:
        working.release()
