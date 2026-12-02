"""An email routine's filters and the sender's checks: an email failing them wakes no routine and
reaches ambient work, one passing them by an aligned signature wakes it, an authenticated one still
runs when only its about check fails, and a body that can't be read, or a message missing from its
thread, keeps the sender's checks without judging the topic."""

import time

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.rep_client import rep_client
from tests.api.routine_filter_cases import (
    INSTRUCTION,
    SPOOFED,
    about_checks,
    gmail_account,
    mail_routine,
    new_mail,
    ran_the_routine,
)
from tests.api.routine_filter_cases import app_options as app_options
from tests.api.rpc import Rpc
from tests.api.test_graph_events import ROUTE as GRAPH_ROUTE
from tests.api.test_graph_events import SECRET
from tests.api.test_graph_mail_catchup import application, bind, mail_health
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_about_check_call
from tests.waits import HANG_GUARD


@pytest.mark.parametrize(
    "results",
    [
        "mx.google.com; spf=pass smtp.mailfrom=bounce@spoof.example; dmarc=fail "
        "(p=REJECT) header.from=acme.com",
        "mx.google.com; spf=softfail smtp.mailfrom=buyer@acme.com; dkim=none",
        "mx.google.com; dkim=pass header.i=@spoof.example; spf=pass smtp.mailfrom=x@spoof.example",
    ],
    ids=["dmarc fails", "nothing passes", "passes only for another domain"],
)
def test_an_email_failing_sender_checks_wakes_no_routine_and_reaches_ambient_work(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    results: str,
) -> None:
    account, door = gmail_account(rpc, browser, fake_google, fake_openai, clock)
    routine = mail_routine(rpc, account)
    fake_openai.reply("Looked at the email quietly.")

    new_mail(rpc, browser, fake_google, clock, door, {"Authentication-Results": results})

    assert ran_the_routine(rpc, fake_openai, routine, 2) is False
    assert about_checks(fake_openai) == []


def test_an_email_passing_sender_checks_by_an_aligned_signature_wakes_the_routine(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account, door = gmail_account(rpc, browser, fake_google, fake_openai, clock)
    routine = mail_routine(rpc, account)
    fake_openai.reply("Looked at the email quietly.")
    results = "mx.google.com; dkim=pass header.i=@mail.acme.com; spf=neutral"

    new_mail(rpc, browser, fake_google, clock, door, {"Authentication-Results": results})

    assert ran_the_routine(rpc, fake_openai, routine, 2) is True


@pytest.mark.parametrize(
    "filters", [{"about": "The PO"}, {"sent_by": ["buyer@acme.com"], "about": "The PO"}]
)
def test_authenticated_email_still_runs_when_only_its_about_check_fails(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    filters: dict[str, object],
) -> None:
    account, door = gmail_account(rpc, browser, fake_google, fake_openai, clock)
    routine = mail_routine(rpc, account, **filters)
    fake_openai.fail(400, when=is_about_check_call)
    fake_openai.reply("Looked at the email quietly.")

    new_mail(rpc, browser, fake_google, clock, door)

    assert ran_the_routine(rpc, fake_openai, routine, 2)


@pytest.mark.parametrize(
    ("sent_by", "headers", "runs"),
    [
        (["buyer@contoso.com"], {}, True),
        (["someone@contoso.com"], {}, False),
        (["buyer@contoso.com"], {"Authentication-Results": SPOOFED}, False),
    ],
)
@pytest.mark.parametrize("body_status", [404, 429], ids=["not_found", "timeout"])
def test_email_body_read_failure_preserves_sender_checks_without_judging_partial_topic(
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    sent_by: list[str],
    headers: dict[str, str],
    runs: bool,
    body_status: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.api import routine_filters

    fake_openai.reply("Connection assessed quietly.")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, fake_microsoft, "user@contoso.com")
        wait_calls(rpc, fake_openai, 1)
        bind(account)
        until = time.monotonic() + HANG_GUARD
        while mail_health(rpc)["state"] != "monitoring":
            assert time.monotonic() < until
            time.sleep(0.05)
        routine = rpc.call(
            "routine.save",
            {
                "name": "Buyer replies",
                "instruction": INSTRUCTION,
                "trigger": {
                    "kind": "event",
                    "source": "graph.mail",
                    "connection_id": account,
                    "sent_by": sent_by,
                    "about": "The signed PO",
                },
            },
        )["routine"]
        fake_microsoft.mailbox("user@contoso.com").add(
            OutlookMail(
                "buyer-po",
                "po-thread",
                "buyer@contoso.com",
                "Signed PO",
                text="The buyer replied with the signed PO.",
                received=clock().isoformat(),
                headers=headers,
            )
        )
        fake_microsoft.answer(
            "GET", "/me/messages", {"error": {"message": "Unavailable"}}, status=body_status
        )
        if body_status == 429:
            monkeypatch.setattr(routine_filters, "_WITHIN", 0.2)
        before = {task["id"] for task in rpc.call("task.list")["tasks"]}
        notice = {
            "value": [
                {
                    "subscriptionId": "sub-mail",
                    "clientState": SECRET,
                    "tenantId": "tenant-one",
                    "changeType": "created",
                    "resource": "me/messages/buyer-po",
                    "resourceData": {"id": "buyer-po", "@odata.etag": "v1"},
                }
            ],
        }

        assert browser.post("/events/graph/" + GRAPH_ROUTE, json=notice).status_code == 202

        until = time.monotonic() + HANG_GUARD
        while True:
            work = [task for task in rpc.call("task.list")["tasks"] if task["id"] not in before]
            if work:
                break
            assert time.monotonic() < until, work
            time.sleep(0.05)
        after = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine["id"])
        assert bool(after["runs"]) is runs
        assert about_checks(fake_openai) == []


def test_email_topic_is_unknown_when_the_exact_message_is_missing_from_its_thread(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.fakes.google_data import Mail, message_json

    account, door = gmail_account(rpc, browser, fake_google, fake_openai, clock)
    routine = mail_routine(rpc, account, sent_by=["buyer@acme.com"], about="The signed PO")
    other = Mail(
        "approval-thread", sender="other@acme.com", subject="Lunch", text="Lunch tomorrow?"
    )
    fake_google.answer(
        "GET",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/threads/approval-thread",
        {"id": "approval-thread", "messages": [message_json(other, "other-message", full=True)]},
    )
    fake_openai.reply('{"verdict":"no"}', when=is_about_check_call)
    fake_openai.reply("Looked at the email quietly.")

    new_mail(rpc, browser, fake_google, clock, door)

    assert ran_the_routine(rpc, fake_openai, routine, 2)
    assert about_checks(fake_openai) == []
