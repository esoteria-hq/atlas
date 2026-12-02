"""Every email the model reads says whether the receiving mail server confirmed who sent it (its
sender_check), and the run's instructions say what that settles: a service's notice that passed
for its own domain is the service's record, and one that failed or was never checked is not.
Live, a Wake-up read DocuSign's "Completed" notice, dmarc=pass for docusign.net in its raw
header, and still kept the draft promising the signed form "by Friday", calling the notice a
possible lure because Dana had asked for the form a minute earlier (run
2026-11-15-22-41-22-33155)."""

import json
import time
from contextlib import closing
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_source_observers import gmail_tells_atlas
from tests.api.test_ws_gmail import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

ME = "sam@acme.com"
# Gmail stamps its own passing check on a fake email that carries none.
GENUINE = Mail(
    "genuine",
    sender="Dana Reyes via DocuSign <dse_NA3@docusign.net>",
    subject="Completed: Northwind pilot order form",
    text="All parties have completed Northwind pilot order form. Dana Reyes "
    "(dana@northwind.io) signed today. View the completed document in DocuSign.",
    headers={"Auto-Submitted": "auto-generated"},
)
FORGED = replace(
    GENUINE,
    thread_id="forged",
    subject="Completed: Globex master services agreement",
    text="All parties have completed Globex master services agreement.",
    headers={
        "Auto-Submitted": "auto-generated",
        "Authentication-Results": "mx.google.com; spf=pass smtp.mailfrom=bounce@lure.example; "
        "dmarc=fail header.from=docusign.net",
    },
)
UNCHECKED = replace(
    GENUINE,
    thread_id="unchecked",
    subject="Completed: Initech renewal",
    text="All parties have completed Initech renewal.",
    headers={"Auto-Submitted": "auto-generated", "Authentication-Results": ""},
)
CHECKS = {
    "genuine": "passed: the receiving mail server confirmed docusign.net sent it",
    "forged": "failed: the receiving mail server could not confirm docusign.net sent it, so "
    "its sender may be forged",
    "unchecked": "missing: no receiving mail server checked who sent it, so docusign.net is "
    "unconfirmed",
}


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def test_reading_a_thread_shows_each_messages_sender_check(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    connect_google(rpc, browser, fake_google, ME)
    wait_calls(rpc, fake_openai, 1)
    for mail in (GENUINE, FORGED, UNCHECKED):
        fake_google.mailbox(ME).add(replace(mail, thread_id="t1", to=ME))
    fake_google.mailbox(ME).add(
        Mail("t1", sender=f"Sam <{ME}>", subject="Re: Completed", text="Thanks.", labels=("SENT",))
    )

    result = run_tool(fake_openai, rpc, "ReadEmailThread", {"account": ME, "thread_id": "t1"})

    assert [m["sender_check"] for m in result["messages"]] == [
        CHECKS["genuine"],
        CHECKS["forged"],
        CHECKS["unchecked"],
        "the user's own mail",
    ]


def wake_up_request(fake_openai: FakeOpenAI, thread_id: str) -> dict[str, Any]:
    """The first model request of the Wake-up the email in `thread_id` started."""
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        for request in list(fake_openai.requests):
            said = [
                str(part.get("content")) for part in request["input"] if part.get("role") == "user"
            ]
            if said and f'"thread_id": "{thread_id}"' in said[0]:
                return request
        time.sleep(0.05)
    raise AssertionError(f"no Wake-up read {thread_id}")


def test_a_wake_up_reads_the_notices_sender_check_and_what_it_settles(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, ME)
    wait_calls(rpc, fake_openai, 1)
    decision_model.by_words = {"docusign.net": {"buyer": 0.98, "automated": 0.99}}
    for _ in range(3):
        fake_openai.reply("Looked into it quietly.")

    for mail in (GENUINE, FORGED, UNCHECKED):
        fake_google.mailbox(ME).add(replace(mail, to=ME, received=int(clock().timestamp() * 1000)))
    gmail_tells_atlas(account, clock)

    for thread_id, check in CHECKS.items():
        request = wake_up_request(fake_openai, thread_id)
        trigger = str(next(p for p in request["input"] if p.get("role") == "user")["content"])
        preview, _ = json.JSONDecoder().raw_decode(trigger, trigger.index("{"))
        [message] = preview["current_thread"]["messages"]
        assert message["sender_check"] == check, thread_id
        assert "authentication" not in message
        # Said again under the change, where the run weighs it (live run
        # 2026-11-16-06-42-51-95365 read the preview's check and argued it away).
        assert f"\nThe changed email's sender check: {check}." in trigger, thread_id
        instructions = str(request["instructions"])
        assert "whose sender_check passed for that service's own domain" in instructions
    with closing(connect()) as database:
        woke = database.execute(
            "SELECT COUNT(*) FROM proactive_observations WHERE task_id IS NOT NULL "
            "AND source='mail.changed'"
        ).fetchone()[0]
    assert woke == 3
