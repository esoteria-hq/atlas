"""Reply-all Cc on email drafts: refuses without thread_id, populates Cc from To+Cc minus To,
own addresses/aliases/+tags, and merges with explicit cc on Gmail and Outlook."""

import json
from contextlib import closing
from email.utils import getaddresses
from typing import Any

from fastapi.testclient import TestClient

from atlas.store import own_addresses
from atlas.store.db import connect
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"


def _propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[list[Json], Json]:
    fake_openai.reply(
        ToolCall("DraftExternalMessage", {"platform": "email", **arguments}, call_id="call-1")
    )
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Reply to everyone on this thread")
    item = next(
        i
        for i in conversation(fake_openai.requests[1])
        if i.get("call_id") == "call-1" and i["type"] == "function_call_output"
    )
    return events, json.loads(item["output"])


def _card(events: list[Json]) -> Json:
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def _addrs(values: list[str]) -> list[str]:
    return [addr.lower() for _, addr in getaddresses(values)]


def test_reply_all_without_thread_id_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT)

    _, output = _propose(
        fake_openai,
        rpc,
        {"to": ["priya@acme.com"], "subject": "Hi", "body": "Hello", "reply_all": True},
    )

    assert "error" in output
    assert "thread_id" in output["error"]


def test_reply_all_on_gmail_excludes_to_own_aliases_and_plus_tags_and_merges_explicit_cc(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    conn_id = connect_google(rpc, browser, fake_google, ACCOUNT)
    with closing(connect()) as db, db:
        own_addresses.keep(db, conn_id, ["rowan.alias@example.com"])
    fake_google.mailbox(ACCOUNT).add(
        Mail(
            "t1",
            sender="Priya Shah <priya@acme.com>",
            subject="Pilot kickoff",
            text="Let's align on dates.",
            to="Rowan <rowan@example.com>, Alex <alex@acme.com>, Rowan Tag <rowan+vip@example.com>",
            cc=(
                "Sam <sam@northwind.io>, Rowan Alias <rowan.alias@example.com>,"
                " Priya <priya@acme.com>"
            ),
        )
    )

    events, _ = _propose(
        fake_openai,
        rpc,
        {
            "thread_id": "t1",
            "body": "Sounds good, Thursday works.",
            "reply_all": True,
            "cc": ["sam@northwind.io", "jordan@northwind.io"],
        },
    )

    email = _card(events)["body"]["email"]
    assert _addrs(email["to"]) == ["priya@acme.com"]
    assert _addrs(email["cc"]) == ["alex@acme.com", "sam@northwind.io", "jordan@northwind.io"]


def test_reply_all_on_outlook_populates_cc(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft
) -> None:
    ms_account = "rowan@contoso.com"
    connect_microsoft(rpc, browser, fake_microsoft, ms_account)
    fake_microsoft.mailbox(ms_account).add(
        OutlookMail(
            "m1",
            "conv-1",
            "Priya Shah <priya@acme.com>",
            "Q4 Plan",
            "Review attached.",
            to=[ms_account, "Alex <alex@acme.com>"],
            cc=["Sam <sam@northwind.io>"],
        )
    )

    events, _ = _propose(
        fake_openai,
        rpc,
        {"thread_id": "conv-1", "body": "Looks great!", "reply_all": True},
    )

    email = _card(events)["body"]["email"]
    assert _addrs(email["to"]) == ["priya@acme.com"]
    assert _addrs(email["cc"]) == ["alex@acme.com", "sam@northwind.io"]
