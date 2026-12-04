"""Expired Graph mail recovery retains every frozen page through interruption and restart."""

import json
import time
from datetime import timedelta
from typing import Any

import pytest

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.google_accounts import connect_microsoft
from tests.api.loop_passes import Passes
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.test_graph_events import ROUTE, SECRET, atlas_sent, graph_tells_atlas
from tests.api.test_proactive_card_recovery import finished
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD, until

MAILBOX = "rep@contoso.com"  # allow-word: rep, the address the file's mail is in


def application(model: FakeOpenAI, microsoft: FakeMicrosoft, clock: MovableClock):
    return create_app(
        openai=model.client(),
        providers=Providers(microsoft.provider()),
        clock=clock,
        observe_sources=True,
        learn_your_voice=False,
    )


def mail_health(rpc: Rpc):
    return next(
        entry
        for entry in rpc.call("source.list")["connections"]
        if entry["provider"] == "microsoft" and entry["product"] == "Outlook"
    )


def result(model: FakeOpenAI, title: str) -> None:
    model.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": title,
                "text": title,
                "category": "answer",
                "reason": "Current actual mail requires useful preparation.",
                "open_item": an_open_item("item: " + title, title),
            },
        )
    )


def bind(account: str) -> None:
    paths.credentials_dir().mkdir(parents=True, exist_ok=True)
    (paths.credentials_dir() / ("graph-event-" + ROUTE + ".json")).write_text(
        json.dumps(
            {
                "connection_id": account,
                "resource": "me/messages",
                "product": "mail",
                "client_state": SECRET,
                "subscription_id": "sub-mail",
                "revision": 1,
                "notification_url": "https://atlas.test/events/graph/" + ROUTE,
                "expires_at": 1999999999,
                "tenant_id": "tenant-one",
            }
        )
    )


def blocked_recovery_messages(microsoft: FakeMicrosoft, clock: MovableClock) -> None:
    box = microsoft.mailbox("rep@contoso.com")
    box.add(
        OutlookMail(
            "recent-missed",
            "recent-thread",
            "buyer@contoso.com",
            "Recent PO",
            text="The recent PO needs invoice preparation.",
            received=(clock() - timedelta(days=2)).isoformat(),
        ),
        OutlookMail(
            "older-missed",
            "older-thread",
            "rep@contoso.com",
            "Older sent promise",
            text="I promised the older customer a proposal.",
            folder="sentitems",
            received=(clock() - timedelta(days=9)).isoformat(),
        ),
    )
    box.forget_delta()
    microsoft.answer(
        "GET",
        "/me/messages/older-missed",
        {
            "error": {
                "code": "ErrorAccessDenied",
                "message": "Older page temporarily inaccessible.",
            }
        },
        status=403,
    )


def test_mail_recovery_records_a_message_atlas_sent_without_an_investigation(
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from contextlib import closing

    from atlas.store import db

    fake_openai.reply("Connection assessed quietly.")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
        wait_calls(rpc, fake_openai, 1)
        bind(account)
        until = time.monotonic() + HANG_GUARD
        while mail_health(rpc)["state"] != "monitoring":
            assert time.monotonic() < until
            time.sleep(0.05)
        atlas_sent(account, "atlas-sent-one")
        fake_microsoft.mailbox("rep@contoso.com").add(
            OutlookMail(
                "atlas-sent-one",
                "pilot-thread",
                "rep@contoso.com",
                "Pilot terms",
                text="Atlas sent these pilot terms for the rep.",
                folder="sentitems",
                received=clock().isoformat(),
            ),
            OutlookMail(
                "buyer-po",
                "po-thread",
                "buyer@contoso.com",
                "Signed PO",
                text="The buyer replied with the signed PO.",
                received=clock().isoformat(),
            ),
        )
        result(fake_openai, "Signed PO")
        graph_tells_atlas(account, clock)
        wait_calls(rpc, fake_openai, 2)
        time.sleep(1)
        assert len(fake_openai.requests) == 2
        assert "signed PO" in str(fake_openai.requests[1]["input"])
        assert not any("Atlas sent these" in str(r["input"]) for r in fake_openai.requests)
        with closing(db.connect()) as database:
            receipts = database.execute(
                "SELECT admitted, task_id FROM proactive_observations "
                "WHERE source='graph.mail' AND resource='me/messages/atlas-sent-one'"
            ).fetchall()
        assert receipts and all(row == (1, None) for row in receipts)


def test_expired_mail_marker_recovers_older_pages_after_restart_without_losing_new_arrivals(
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    paths.config_file().write_text("proactivity:\n  catchup_days: 14\n")
    fake_openai.reply("Connection assessed quietly.")
    box = fake_microsoft.mailbox("rep@contoso.com")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
        wait_calls(rpc, fake_openai, 1)
        bind(account)
        until = time.monotonic() + HANG_GUARD
        while mail_health(rpc)["state"] != "monitoring":
            assert time.monotonic() < until
            time.sleep(0.05)
        blocked_recovery_messages(fake_microsoft, clock)
        result(fake_openai, "Recent missed mail")
        graph_tells_atlas(account, clock)
        wait_calls(rpc, fake_openai, 2)
        first = rpc.call("execution.list")["cards"][0]
        finished(rpc, first["id"])
        until = time.monotonic() + HANG_GUARD
        while mail_health(rpc)["state"] != "interrupted":
            assert time.monotonic() < until, mail_health(rpc)
            time.sleep(0.05)
        assert "Microsoft" in mail_health(rpc)["reason"]
        assert fake_microsoft.calls("/me/messages/older-missed")
    clock.now += timedelta(days=1)
    box.add(
        OutlookMail(
            "after-cutoff",
            "new-thread",
            "buyer@contoso.com",
            "New independent reply",
            text="This reply arrived after the recovery cutoff.",
            received=clock().isoformat(),
        )
    )
    fake_microsoft.answer(
        "GET",
        "/me/messages/older-missed",
        {
            "id": "older-missed",
            "conversationId": "older-thread",
            "subject": "Older sent promise",
            "receivedDateTime": (clock() - timedelta(days=10, minutes=16)).isoformat(),
            "from": {"emailAddress": {"address": "rep@contoso.com"}},
        },
    )
    result(fake_openai, "Older missed mail")
    result(fake_openai, "Post-cutoff mail")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 3)
        graph_tells_atlas(account, clock)
        wait_calls(rpc, fake_openai, 4)
        cards = rpc.call("execution.list")["cards"]
        assert {finished(rpc, card["id"])["title"] for card in cards} == {
            "Older missed mail",
            "Post-cutoff mail",
        }
        # The first day's result faded off Home when that day ended, and is still kept.
        assert finished(rpc, first["id"])["title"] == "Recent missed mail"
        assert "I promised the older customer" in str(fake_openai.requests[2]["input"])
        assert "arrived after the recovery cutoff" in str(fake_openai.requests[3]["input"])
        assert len(fake_openai.requests) == 4


def test_a_restart_gives_an_interrupted_mailbox_its_quiet_retries_again_before_a_stuck_card(
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Atlas retries a source quietly only while it runs, so the day it was stopped is no part of
    the 15 minutes a source may stay Interrupted before its card (2026-11-08: "Atlas stopped
    watching Outlook" came at a restart a day later, before the first retry)."""
    monkeypatch.setattr("atlas.api.stuck_connections.PASS_EVERY", 0.05)
    passes = Passes(monkeypatch, "atlas.api.stuck_connections.sync")
    paths.config_file().write_text("proactivity:\n  catchup_days: 14\n")
    fake_openai.reply("Connection assessed quietly.")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, fake_microsoft, MAILBOX)
        wait_calls(rpc, fake_openai, 1)
        bind(account)
        until(lambda: mail_health(rpc)["state"] == "monitoring")
        blocked_recovery_messages(fake_microsoft, clock)
        result(fake_openai, "Recent missed mail")
        graph_tells_atlas(account, clock)
        wait_calls(rpc, fake_openai, 2)
        finished(rpc, rpc.call("execution.list")["cards"][0]["id"])
        until(lambda: mail_health(rpc)["state"] == "interrupted")
        passes.wait()
    clock.now += timedelta(days=1)
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        passes.wait()
        assert mail_health(rpc)["state"] == "interrupted"
        assert stopped_watching(rpc) == []

        clock.now += timedelta(minutes=16)
        [card] = until(lambda: stopped_watching(rpc))
        assert "Try again checks it now" in card["stuck_reason"]


def stopped_watching(rpc: Rpc) -> list[dict[str, Any]]:
    return [
        card
        for card in rpc.call("execution.list")["cards"]
        if card["title"] == "Atlas stopped watching Outlook"
    ]


def test_a_message_in_a_custom_folder_is_recovered_once_after_restart(
    fake_microsoft: FakeMicrosoft, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    fake_openai.reply("Connection assessed quietly.")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
        wait_calls(rpc, fake_openai, 1)
        bind(account)
        until = time.monotonic() + HANG_GUARD
        while mail_health(rpc)["state"] != "monitoring":
            assert time.monotonic() < until
            time.sleep(0.05)
    clock.now += timedelta(hours=2)
    fake_microsoft.mailbox("rep@contoso.com").add(
        OutlookMail(
            "filed-by-rule",
            "filed-thread",
            "buyer@contoso.com",
            "Purchase order filed by a rule",
            text="The signed purchase order is ready.",
            folder="customer-folder",
            received=clock().isoformat(),
        )
    )
    result(fake_openai, "Filed purchase order")
    with (
        rep_client(application(fake_openai, fake_microsoft, clock)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 2)
        assert "signed purchase order" in str(fake_openai.requests[-1]["input"])
        assert len(fake_openai.requests) == 2
