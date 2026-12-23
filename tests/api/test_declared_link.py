"""Existing Link lifecycle receipts wake Atlas without a second purchase or credential exposure."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.cloud_computers import name_cloud_computer
from tests.api.finance_chat import switch_finance
from tests.api.rpc import Rpc
from tests.api.test_ws_link_purchases import CHECKOUT, MAYA, fills, look, propose
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_link import FakeLink, holds_test_card
from tests.fakes.fake_openai import FakeOpenAI, conversation
from tests.waits import until as wait_for


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True, "look_every": 0.01}


def test_existing_link_denial_is_current_context_without_repeating_purchase(
    rpc: Rpc,
    browser: TestClient,
    fake_link: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.api.loop_passes import Passes

    switch_finance(link=True)
    name_cloud_computer()
    fake_link.add_user(MAYA)
    fake_cloud_computer.page(
        CHECKOUT, title="Checkout · SaaStr", snapshot="Total $399.00\n[7] Pay now"
    )
    fake_openai.reply("Connected Link assessment quiet.")
    url = rpc.call("connection.start", {"provider": "link"})["url"]
    browser.get("/oauth/callback", params=fake_link.returned(url, MAYA))
    wait_for(lambda: len(fake_openai.requests) == 1)
    looks = Passes(monkeypatch, "atlas.api.source_observers.receive_promises")
    propose(fake_openai, rpc)
    looks.wait()
    looks.wait()
    fake_openai.reply("The denied purchase needs no further action.")
    fake_link.deny(fake_link.only_spend_request().id)
    look(clock)
    wait_for(lambda: "Nothing was charged" in str(conversation(fake_openai.requests[-1])))
    assert "current retained evidence" in str(conversation(fake_openai.requests[-1]))
    assert len(fake_link.asked("POST", "/spend_requests")) == 1
    assert fills(fake_cloud_computer) == []
    assert not holds_test_card(str(fake_openai.requests))


def test_unchanged_link_purchase_does_not_write_to_the_database_on_every_collect(
    clock: MovableClock, fake_link: FakeLink
) -> None:
    from contextlib import closing
    from datetime import timedelta

    from atlas.api import declared_lifecycle
    from atlas.connections.clients import Clients
    from atlas.connections.reach import Reach, Using
    from atlas.integrations.providers import Providers
    from atlas.store import approvals, connections, observations, sessions
    from atlas.store.db import connect, open_database

    switch_finance(link=True)
    with closing(connect()) as database, closing(open_database()) as observer:
        now = clock().timestamp()
        account = connections.save_connection(
            database,
            provider="link",
            address=MAYA.email,
            name=MAYA.name,
            scopes=(),
            now=now,
        )
        sessions.create_session(database, "s-link", source="chat", model="test", now=now)
        card = approvals.create_card(
            database,
            session_id="s-link",
            tool_call_id="buy-1",
            connection_id=account.id,
            account=MAYA.email,
            kind="finance.buy",
            payload={"provider": "link", "link_status": "pending"},
            summary="Buy SaaStr ticket",
            now=now,
        )
        provider = fake_link.provider()
        reach = Reach(account, provider, Using(database, Providers(provider), clock), Clients({}))

        declared_lifecycle.collect(reach)
        (before,) = observer.execute("PRAGMA data_version").fetchone()

        clock.now = clock.now + timedelta(seconds=5)
        declared_lifecycle.collect(reach)
        (after,) = observer.execute("PRAGMA data_version").fetchone()
        assert after == before

        database.execute(
            "UPDATE approvals SET payload=? WHERE id=?",
            ('{"provider": "link", "link_status": "denied"}', card.id),
        )
        declared_lifecycle.collect(reach)
        found = observations.pending(database, [account.id], now=clock().timestamp())
        assert any(o.resource == f"link.purchase:{card.id}" for o in found)
