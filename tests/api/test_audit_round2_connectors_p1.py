"""Red-first tests for Round-2 Group 2 Connectors, OAuth, and Approvals P1s (P1.5-P1.11)."""

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, cast

import httpx
import pytest

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.sign_ins import DeviceSignIn, SignIns
from atlas.approvals import approvals, checkouts
from atlas.connections import instant_microsoft
from atlas.connections.reach import Reach, Using
from atlas.integrations import figma, github, graph_event_bindings, linear, own_apps, tokens
from atlas.integrations.cloud_computer import CheckoutResult, CloudComputer, OneTimeCard
from atlas.integrations.oauth import Account, OAuthError, SignedOut
from atlas.integrations.own_apps import OwnApp
from atlas.integrations.providers import Providers, providers_from_config
from atlas.integrations.tokens import Tokens
from atlas.store import failed_cards, purchases
from atlas.store.approvals import Card, find_card
from atlas.store.db import connect
from atlas.store.sessions import create_session
from tests.fakes.clock import MovableClock

NOW = 1_794_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_p1_5_github_device_flow_token_without_refresh_token_raises_signed_out() -> None:
    app = github.github_app("cid", "")
    revoked = Tokens("gho_revoked_device_token", "", None, ("repo",))

    def fail_if_called(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("Should raise SignedOut without posting empty refresh_token")

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail_if_called)) as http:
            with pytest.raises(SignedOut):
                await github.refresh(app, http, revoked, now=NOW)

    asyncio.run(run())


def test_p1_6_retry_auto_review_card_holding_failed_inner_card_succeeds(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=NOW)
    inner = approvals.cards.create_card(
        database,
        session_id="chat-1",
        tool_call_id="call-inner",
        connection_id="conn-1",
        account="dana@acme.test",
        kind="email.send",
        payload={"to": ["bob@acme.test"], "subject": "Hi", "body": "Hello"},
        summary="Send email",
        now=NOW,
    )
    outer = approvals.cards.create_card(
        database,
        session_id="chat-1",
        tool_call_id="call-outer",
        connection_id=None,
        account="",
        kind="auto_review.action",
        payload={"held_card_id": inner.id},
        summary="Review send email",
        now=NOW,
    )
    # Simulate first try: outer approved, inner approved and failed.
    approvals.approve(database, outer.id, {}, now=NOW, by="pressed")
    approvals.approve(database, inner.id, {}, now=NOW, by="pressed")
    approvals.cards.finish(database, inner.id, "failed", problem="transient 503")
    approvals.cards.finish(database, outer.id, "failed", problem="transient 503")

    # Now user presses Try again on the outer card.
    retried_outer = failed_cards.try_again(database, outer.id, now=NOW + 10, by="pressed")
    assert retried_outer is not None
    inner_failed = find_card(database, inner.id)
    assert inner_failed is not None

    using = Using(database, Providers(), MovableClock(datetime.fromtimestamp(NOW + 10, tz=UTC)))
    desk = ApprovalDesk.__new__(ApprovalDesk)
    desk._using = using  # pyright: ignore[reportPrivateUsage] - minimal harness for _carry_out_held

    async def fake_carry_out(card: Card) -> Card:
        done = approvals.cards.finish(database, card.id, "sent", result_id="msg-1")
        assert done is not None
        return done

    desk._carry_out = fake_carry_out  # pyright: ignore[reportPrivateUsage] - isolates _carry_out_held

    done = asyncio.run(
        desk._carry_out_held(retried_outer, inner_failed)  # pyright: ignore[reportPrivateUsage] - tests held retry path
    )
    assert done.status == "sent", f"Expected retry of held inner card to succeed, got {done}"


def test_p1_7_removing_own_app_preserves_key_provider_for_dual_mode_connectors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env in (
        "FIGMA_CLIENT_ID",
        "FIGMA_CLIENT_SECRET",
        "NOTION_CLIENT_ID",
        "NOTION_CLIENT_SECRET",
        "LINEAR_CLIENT_ID",
        "LINEAR_CLIENT_SECRET",
    ):
        monkeypatch.delenv(env, raising=False)

    async def run() -> None:
        providers = providers_from_config()
        try:
            for name in ("figma", "notion", "linear"):
                await providers.save_own_app(OwnApp(name, "cid-1", "csec-1"))
                assert providers.get(name) is not None
                await providers.remove_own_app(name)
                restored = providers.get(name)
                assert restored is not None, f"{name} key-only provider disappeared on remove"
                assert restored.app.client_id == ""
                assert own_apps.load(name) is None
        finally:
            await providers.aclose()

    asyncio.run(run())


def test_p1_8_linear_and_figma_account_map_provider_error_to_oauth_error() -> None:
    tok = Tokens("access-123", "refresh-123", NOW + 3600, ())

    def server_500(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "upstream down"})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(server_500)) as http:
            with pytest.raises(OAuthError):
                await linear.account(http, tok)
            with pytest.raises(OAuthError):
                await figma.account(http, tok)

    asyncio.run(run())


def test_p1_9_link_failed_and_ramp_take_over_cards_are_not_retryable_stuck(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=NOW)
    link_card = approvals.cards.create_card(
        database,
        session_id="chat-1",
        tool_call_id="call-link",
        connection_id="conn-link",
        account="dana@acme.test",
        kind="finance.buy",
        payload={"provider": "link", "spend_request": "sr-1"},
        summary="Buy with Link",
        now=NOW,
    )
    purchases.settle_waiting(
        database,
        link_card.id,
        "failed",
        problem="You denied it in Link.",
        payload={**link_card.payload, "link_status": "denied"},
        now=NOW,
    )
    assert link_card.id not in failed_cards.stuck(database, [link_card.id])

    ramp_card = approvals.cards.create_card(
        database,
        session_id="chat-1",
        tool_call_id="call-ramp",
        connection_id="conn-ramp",
        account="dana@acme.test",
        kind="finance.buy",
        payload={
            "provider": "ramp",
            "merchant": "SaaStr",
            "card": {"fund_id": "fund-1", "name": "Ramp Agent Card"},
            "amount": {"display": "$399.00", "amount_minor": 39900, "currency": "USD"},
            "checkout": {"pay_button": 7, "evidence": "ev-1"},
        },
        summary="Buy with Ramp",
        now=NOW,
    )
    approvals.cards.start_sending(database, ramp_card.id, ramp_card.payload, now=NOW)

    class _TakeOverComputer:
        async def fill_and_pay(self, *_args: Any, **_kwargs: Any) -> CheckoutResult:
            return CheckoutResult("take_over", "Card fields in iframe.")

    paid = asyncio.run(
        checkouts.pay(
            ramp_card,
            cast(CloudComputer, _TakeOverComputer()),
            OneTimeCard(
                number="4242424242421984",
                expiry_month=12,
                expiry_year=2028,
                cvc="123",
                name="Dana",
            ),
            valid_until="2026-10-10T03:00:00Z",
            database=database,
        )
    )
    approvals.cards.finish(
        database, ramp_card.id, paid.status, problem=paid.problem, outcome=paid.outcome
    )
    assert ramp_card.id not in failed_cards.stuck(database, [ramp_card.id])


def test_p1_10_device_flow_follow_catches_credentials_shut_and_rolls_back_db(
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.api import sign_ins as sign_ins_mod
    from atlas.integrations import device_flow

    async def no_wait(_seconds: float) -> None:
        return None

    providers = Providers(wait=no_wait)
    sign_ins = SignIns(
        database,
        providers,
        profile="test",
        clock=MovableClock(datetime.fromtimestamp(NOW, tz=UTC)),
        on_connected=lambda _cid: None,
    )
    code = device_flow.DeviceCode(
        device_code="dc-1",
        user_code="ABCD-1234",
        verification_uri="https://github.com/login/device",
        interval=0.0,
        expires_at=NOW + 600,
    )
    flow = DeviceSignIn("github", code)
    sign_ins._by_code["github"] = flow  # pyright: ignore[reportPrivateUsage] - seeds active code

    async def fake_ask(*_args: Any, **_kwargs: Any) -> Tokens:
        return Tokens("gho_tok", "", None, ("repo",))

    async def fake_account(*_args: Any, **_kwargs: Any) -> Account:
        return Account("dana@github.test", "Dana", member="42")

    def shut_save_tokens(_cid: str, _toks: Tokens) -> None:
        raise tokens.CredentialsShut("Vault key missing")

    monkeypatch.setattr(device_flow, "ask", fake_ask)
    monkeypatch.setattr(sign_ins_mod, "account", fake_account)
    monkeypatch.setattr(sign_ins_mod, "save_tokens", shut_save_tokens)

    provider = providers_from_config().get("github")
    assert provider is not None
    asyncio.run(sign_ins._follow(flow, provider))  # pyright: ignore[reportPrivateUsage] - tests device poller

    assert flow.state == "refused"
    assert sign_ins.problem is not None
    # DB row must have rolled back when save_tokens raised CredentialsShut!
    assert database.execute("SELECT COUNT(*) FROM connections").fetchone()[0] == 0


def test_p1_11_instant_microsoft_reconfigures_when_callback_origin_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old_binding = graph_event_bindings.Binding(
        connection_id="conn-ms-1",
        resource="me/mailFolders/inbox/messages",
        product="mail",
        client_state="secret-state",
        subscription_id="sub-old",
        revision=1,
        notification_url="https://old-tunnel.example/graph/route-1",
        expires_at=NOW + 3600,
    )
    reconfigured: list[tuple[str, graph_event_bindings.Binding]] = []

    def fake_for_connection(_cid: str) -> list[tuple[str, graph_event_bindings.Binding]]:
        return [("route-1", old_binding)]

    monkeypatch.setattr(instant_microsoft, "for_connection", fake_for_connection)

    async def fake_configure(
        _reach: Reach, route: str, bound: graph_event_bindings.Binding
    ) -> graph_event_bindings.Binding:
        reconfigured.append((route, bound))
        return bound

    monkeypatch.setattr(instant_microsoft, "configure", fake_configure)

    class _Broker:
        async def route(self, _kind: str, _route: str, _cid: str) -> str:
            return "https://new-tunnel.example/graph/route-1"

    class _Conn:
        id = "conn-ms-1"

    class _Reach:
        connection = _Conn()

    asyncio.run(
        instant_microsoft._missing(  # pyright: ignore[reportPrivateUsage] - tests callback update
            cast(Reach, _Reach()),
            cast(Any, _Broker()),
            product="mail",
            resource="me/mailFolders/inbox/messages",
        )
    )
    assert len(reconfigured) == 1
    route, bound = reconfigured[0]
    assert route == "route-1"
    assert bound.notification_url == "https://new-tunnel.example/graph/route-1"
    assert bound.revision == 2
