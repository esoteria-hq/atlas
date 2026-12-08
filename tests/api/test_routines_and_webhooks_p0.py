"""Routines and self-hosted webhook P0 regressions:
1. RelayBroker restart re-claims existing Google Calendar/Drive, Microsoft Graph, and Linear routes.
2. One failed sub-product during InstantSources.install never poisons sibling products.
3. Custom webhook routines register with RouteBroker, re-claim on restart, and return callback_url.
"""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Generator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas.api import google_observers, source_handlers
from atlas.connections.instant_sources import InstantSources
from atlas.connections.reach import Using, reach_by_id
from atlas.integrations import (
    google_event_bindings,
    graph_event_bindings,
    linear_events,
)
from atlas.integrations.direct_broker import DirectBroker
from atlas.integrations.google import GOOGLE_SCOPES
from atlas.integrations.microsoft import MICROSOFT_SCOPES
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.route_broker import NotRouted, RouteBroker
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.one_off_tasks import OneOffTasks
from atlas.store import connections, db
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
NOW_TS = NOW.timestamp()


class _RecordingBroker(RouteBroker):
    def __init__(
        self,
        public_url: str = "https://hooks.example.com",
        *,
        fail_gmail: bool = False,
    ) -> None:
        super().__init__()
        self.public_url = public_url
        self.fail_gmail = fail_gmail
        self.claimed: list[tuple[str, str, str]] = []

    def present(self) -> bool:
        return True

    async def route(self, provider: str, route: str, connection_id: str) -> str:
        self.claimed.append((provider, route, connection_id))
        return f"{self.public_url}/events/{provider}/{route}"

    async def gmail(self, route: str, connection_id: str, token: str) -> Any:
        if self.fail_gmail:
            raise NotRouted("Gmail Pub/Sub is not configured on this self-hosted engine.")
        return await super().gmail(route, connection_id, token)


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[sqlite3.Connection]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    with closing(db.connect()) as conn:
        yield conn


def test_relay_restart_reclaims_existing_google_graph_and_linear_routes(
    isolated_db: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    fake_google = FakeGoogle(clock)
    fake_google.calendar("dana@acme.com")
    exp_ms = str(int((NOW_TS + 86400) * 1000))
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/calendar/v3/calendars/dana@acme.com/events/watch",
        {"id": "ch-cal", "resourceId": "res-cal", "expiration": exp_ms},
    )
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/drive/v3/changes/watch",
        {"id": "ch-drive", "resourceId": "res-drive", "expiration": exp_ms},
    )
    fake_ms = FakeMicrosoft(clock)
    fake_linear = Provider(
        app=OAuthApp(
            provider="linear",
            name="Linear",
            client_id="cid",
            client_secret="sec",
            authorize_url="https://linear.app/oauth/authorize",
            token_url="https://api.linear.app/oauth/token",
            scopes=("read",),
        ),
        http=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={"data": {}}))
        ),
    )

    google_acc = connections.save_connection(
        isolated_db,
        provider="google",
        address="dana@acme.com",
        name="Dana",
        scopes=tuple(GOOGLE_SCOPES),
        now=NOW_TS,
    )
    ms_acc = connections.save_connection(
        isolated_db,
        provider="microsoft",
        address="dana@contoso.com",
        name="Dana",
        scopes=tuple(MICROSOFT_SCOPES),
        now=NOW_TS,
    )
    lin_acc = connections.save_connection(
        isolated_db,
        provider="linear",
        address="dana@acme.com",
        name="Dana",
        scopes=("read",),
        now=NOW_TS,
    )
    save_tokens(google_acc.id, fake_google.signed_in("dana@acme.com"))
    save_tokens(ms_acc.id, fake_ms.signed_in("dana@contoso.com"))
    save_tokens(lin_acc.id, Tokens("ltok", "", NOW_TS + 86400, ("read",)))

    cal_route = "1" * 32
    drive_route = "2" * 32
    graph_mail_route = "3" * 32
    graph_cal_route = "4" * 32
    linear_route = "5" * 32

    google_event_bindings.save(
        cal_route,
        google_event_bindings.Binding(
            google_acc.id,
            "calendar",
            ("primary",),
            1,
            f"https://hooks.example.com/events/google/{cal_route}",
        ),
    )
    google_event_bindings.save(
        drive_route,
        google_event_bindings.Binding(
            google_acc.id,
            "drive",
            (google_event_bindings.WHOLE_DRIVE,),
            1,
            f"https://hooks.example.com/events/google/{drive_route}",
        ),
    )
    graph_event_bindings.save(
        graph_mail_route,
        graph_event_bindings.Binding(
            ms_acc.id,
            "me/messages",
            "mail",
            "s" * 32,
            "sub-mail",
            1,
            f"https://hooks.example.com/events/graph/{graph_mail_route}",
            NOW_TS + 3600,
        ),
    )
    graph_event_bindings.save(
        graph_cal_route,
        graph_event_bindings.Binding(
            ms_acc.id,
            "me/events",
            "calendar",
            "s" * 32,
            "sub-cal",
            1,
            f"https://hooks.example.com/events/graph/{graph_cal_route}",
            NOW_TS + 3600,
        ),
    )
    linear_events.save(
        linear_route,
        linear_events.Binding(
            lin_acc.id,
            "",
            1,
            "",
            ("create", "update"),
            "x" * 24,
            ambient=True,
            member_id="user-1",
        ),
    )

    broker = _RecordingBroker(fail_gmail=True)
    using = Using(
        isolated_db,
        Providers(fake_google.provider(), fake_ms.provider(), fake_linear),
        clock,
    )
    instant = InstantSources(using, broker, OneOffTasks())
    asyncio.run(instant.install_all())

    claimed_routes = {(prov, r) for prov, r, _cid in broker.claimed}
    assert ("google", cal_route) in claimed_routes
    assert ("google", drive_route) in claimed_routes
    assert ("graph", graph_mail_route) in claimed_routes
    assert ("graph", graph_cal_route) in claimed_routes
    assert ("linear", linear_route) in claimed_routes


def test_single_product_setup_failure_does_not_poison_sibling_products(
    isolated_db: sqlite3.Connection,
) -> None:
    clock = MovableClock(NOW)
    fake_google = FakeGoogle(clock)
    fake_google.calendar("dana@acme.com")
    exp_ms = str(int((NOW_TS + 86400) * 1000))
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/calendar/v3/calendars/dana@acme.com/events/watch",
        {"id": "ch-cal", "resourceId": "res-cal", "expiration": exp_ms},
    )
    fake_google.answer(
        "POST",
        "www.googleapis.com",
        "/drive/v3/changes/watch",
        {"id": "ch-drive", "resourceId": "res-drive", "expiration": exp_ms},
    )

    google_acc = connections.save_connection(
        isolated_db,
        provider="google",
        address="dana@acme.com",
        name="Dana",
        scopes=tuple(GOOGLE_SCOPES),
        now=NOW_TS,
    )
    save_tokens(google_acc.id, fake_google.signed_in("dana@acme.com"))

    # DirectBroker with NO Gmail Pub/Sub topic: Calendar & Drive install, Gmail raises NotRouted.
    broker = DirectBroker("https://hooks.example.com")
    using = Using(isolated_db, Providers(fake_google.provider()), clock)
    instant = InstantSources(using, broker, OneOffTasks())
    asyncio.run(instant.install(google_acc.id))
    reach = reach_by_id(using, google_acc.id)
    assert reach is not None
    asyncio.run(google_observers.collect(reach))

    result = source_handlers.describe(isolated_db, None, NOW_TS)
    by_product = {
        row.product: (row.state, row.reason)
        for row in result.connections
        if row.connection_id == google_acc.id
    }
    assert by_product["Calendar"][0] == "monitoring", by_product["Calendar"]
    assert by_product["Drive"][0] == "monitoring", by_product["Drive"]
    # Gmail without Pub/Sub on self-hosted falls back to polling ("none"), not "needs_setup".
    assert by_product["Gmail"][0] == "none", by_product["Gmail"]
    assert all("gmail_topic" not in reason for _state, reason in by_product.values())


def test_custom_webhook_registers_with_broker_reclaims_on_restart_and_returns_callback_url(
    monkeypatch: pytest.MonkeyPatch,
    rpc: Rpc,
) -> None:
    monkeypatch.setenv("ATLAS_PUBLIC_URL", "https://hooks.example.com")
    from atlas.store import db as live_db

    routine_id = rpc.call(
        "routine.save",
        {
            "name": "Alert from Stripe",
            "instruction": "Handle alert",
            "trigger": {"kind": "event", "source": "custom.webhook"},
            "enabled": False,
        },
    )["routine"]["id"]

    created = rpc.call(
        "webhook.create",
        {
            "routine_id": routine_id,
            "fields": [{"name": "subject", "kind": "string", "required": True}],
        },
    )
    route = created["route"]
    assert created["callback_url"] == f"https://hooks.example.com/events/custom/{route}"

    listed = rpc.call("webhook.list", {"routine_id": routine_id})
    assert listed["webhooks"][0]["callback_url"] == (
        f"https://hooks.example.com/events/custom/{route}"
    )

    # Simulate engine restart with a fresh broker: install_all() re-claims the custom route.
    broker = _RecordingBroker("https://hooks.example.com")
    with closing(live_db.connect()) as conn:
        using = Using(conn, Providers(), MovableClock(NOW))
        instant = InstantSources(using, broker, OneOffTasks())
        asyncio.run(instant.install_all())
    assert ("custom", route) in {(prov, r) for prov, r, _cid in broker.claimed}
