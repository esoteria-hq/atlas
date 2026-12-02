"""An email routine narrowed by who an email is from and what it is about: a Gmail or Outlook email
outside its filters reaches Atlas's ambient work as if the routine weren't there."""

import json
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
    ("filters", "verdict", "runs"),
    [
        ({"sent_by": ["kofi@acme.com"]}, None, False),
        ({"sent_by": ["acme.com"]}, None, True),
        ({"about": "The PO for the Acme deal"}, "no", False),
        ({"about": "The PO for the Acme deal"}, "unsure", True),
    ],
)
def test_an_email_outside_the_routines_filters_reaches_ambient_work(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    filters: dict[str, object],
    verdict: str | None,
    runs: bool,
) -> None:
    account, door = gmail_account(rpc, browser, fake_google, fake_openai, clock)
    routine = mail_routine(rpc, account, **filters)
    if verdict is not None:
        fake_openai.reply(json.dumps({"verdict": verdict}), when=is_about_check_call)
    fake_openai.reply("Looked at the email quietly.")

    new_mail(rpc, browser, fake_google, clock, door)

    assert ran_the_routine(rpc, fake_openai, routine, 2) is runs
    if verdict is not None:
        (asked,) = about_checks(fake_openai)
        assert "The PO has been signed" in str(asked["input"])


@pytest.mark.parametrize(
    ("filters", "verdict", "runs", "headers"),
    [
        ({"sent_by": ["Kofi"]}, None, False, {}),
        ({"sent_by": ["@contoso.com"]}, None, True, {}),
        ({"about": "The Acme field visit dates"}, "no", False, {}),
        ({"about": "The signed PO"}, "yes", True, {}),
        ({}, None, False, {"Authentication-Results": SPOOFED}),
    ],
)
def test_an_outlook_email_outside_the_routines_filters_reaches_ambient_work(
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    filters: dict[str, object],
    verdict: str | None,
    runs: bool,
    headers: dict[str, str],
) -> None:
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
                    **filters,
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
        if verdict is not None:
            fake_openai.reply(json.dumps({"verdict": verdict}), when=is_about_check_call)
        fake_openai.reply("Looked at the email quietly.")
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
            ]
        }

        assert browser.post("/events/graph/" + GRAPH_ROUTE, json=notice).status_code == 202

        assert ran_the_routine(rpc, fake_openai, routine, 2) is runs
        if verdict is not None:
            (asked,) = about_checks(fake_openai)
            assert "signed PO" in str(asked["input"])
