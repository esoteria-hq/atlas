"""A chat's Connect card: only for an app this Atlas can connect, and for one already connected only
when it names another account or workspace the work needs."""

import asyncio
import json
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from sqlite3 import Connection

import httpx
import pytest

from atlas import paths
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.memory.store import MemoryStore
from atlas.store import connect_cards, custom_mcp
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session, find_session
from atlas.tools.ask_to_connect import SCHEMA
from atlas.tools.registry import ToolContext, ToolOutcome, dispatch
from atlas.tools.step_words import shown_summary
from atlas.tools.tool_context import CatalogContext, RunContext, ServiceContext
from atlas.workspace import Workspace


def test_an_app_this_atlas_cant_connect_is_a_finding_not_a_card_or_a_failed_step() -> None:
    with closing(connect()) as database:
        context = ToolContext(
            "chat-1",
            MemoryStore(),
            database,
            services=ServiceContext(providers=Providers()),
            run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
            catalog=CatalogContext(offered=frozenset({"AskToConnect"})),
        )
        outcome = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"connector": "hubspot", "why": "to update the Acme deal"}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )

        assert outcome.ok
        assert outcome.summary == "HubSpot can't be connected in this Atlas yet."
        assert not outcome.ends_run
        said = json.loads(outcome.output)["next"]
        assert "isn't available to connect" in said
        assert "in their words (no card or tool named)" in said
        assert connect_cards.of_session(database, "chat-1") == []


def _ask(database: Connection, connector: str) -> ToolOutcome:
    context = ToolContext(
        "chat-1",
        MemoryStore(),
        database,
        services=ServiceContext(providers=Providers()),
        run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
        catalog=CatalogContext(offered=frozenset({"AskToConnect"})),
    )
    return asyncio.run(
        dispatch(
            "AskToConnect",
            json.dumps({"connector": connector, "why": "to read the Acme invoices"}),
            context,
            offered=frozenset({"AskToConnect"}),
        )
    )


def test_an_app_the_connectors_page_lacks_is_refused_with_the_apps_that_can_be_connected() -> None:
    with closing(connect()) as database:
        save_connection(
            database, provider="stripe", address="maya@acme.com", name="", scopes=(), now=0
        )

        outcome = _ask(database, "acme-billing")

        assert not outcome.ok and not outcome.ends_run
        refused = json.loads(outcome.output)["error"]
        listed = refused.split("Apps the user can connect here with AskToConnect: ")[1]
        assert "instantly" in listed and "clay" in listed
        assert "stripe" not in listed and "hubspot" not in listed
        assert "instantly" not in shown_summary(outcome.summary)


def test_an_app_this_atlas_cant_connect_points_atlas_at_one_it_can() -> None:
    with closing(connect()) as database:
        outcome = _ask(database, "hubspot")

        assert "instantly" in json.loads(outcome.output)["next"]


def _add_server(database: Connection, url: str) -> ToolOutcome:
    if find_session(database, "chat-1") is None:
        create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=1)
    context = ToolContext(
        "chat-1",
        MemoryStore(),
        database,
        clock=lambda: datetime.fromtimestamp(1000, UTC),
        services=ServiceContext(providers=Providers()),
        run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
        catalog=CatalogContext(offered=frozenset({"ask_to_connect"})),
    )
    return asyncio.run(
        dispatch(
            "ask_to_connect",
            json.dumps({"server_url": url, "why": "to read our team's runbooks"}),
            context,
            offered=frozenset({"ask_to_connect"}),
        )
    )


def test_a_server_the_user_names_by_its_address_waits_on_a_custom_mcp_card() -> None:
    with closing(connect()) as database:
        outcome = _add_server(database, "https://mcp.runbooks.example.com/mcp ")

        assert outcome.ok and outcome.ends_run
        [card] = connect_cards.of_session(database, "chat-1")
        assert (card.connector, card.server_url, card.name) == (
            "custom_mcp",
            "https://mcp.runbooks.example.com/mcp",
            "mcp.runbooks.example.com",
        )


def test_a_server_in_atlass_catalog_waits_on_its_catalog_entry_not_a_custom_one() -> None:
    paths.config_file().write_text("hosted_mcp:\n  enabled: [21st]\n")
    with closing(connect()) as database:
        outcome = _add_server(database, "https://21st.dev/api/other")

        assert outcome.ok
        [card] = connect_cards.of_session(database, "chat-1")
        assert (card.connector, card.server_url) == ("custom_mcp", "https://21st.dev/api/mcp")
        assert json.loads(outcome.output)["message"].startswith(
            "Asked the user to connect 21st.dev;"
        )
        assert json.loads(outcome.output)["card"] == (
            f"Connecting 21st.dev is now a card in the chat (id: {card.id})."
        )


def test_a_catalog_server_switched_off_here_is_a_finding_not_a_card() -> None:
    from atlas import config

    config.serve_as("hosted")
    paths.config_file().write_text("hosted_mcp:\n  disabled: [21st]\n")
    with closing(connect()) as database:
        outcome = _add_server(database, "https://21st.dev/api/mcp")

        assert outcome.ok and not outcome.ends_run
        assert json.loads(outcome.output)["message"] == (
            "21st.dev is switched off. It isn't available to connect yet."
        )
        assert connect_cards.of_session(database, "chat-1") == []


def test_an_address_add_custom_mcp_would_refuse_raises_no_card() -> None:
    from atlas import config

    config.serve_as("hosted")
    with closing(connect()) as database:
        for refused in (
            "http://mcp.runbooks.example.com/mcp",
            "https://10.0.0.5/mcp",
            "https://mcp.example.com/mcp?api_key=secret",
        ):
            outcome = _add_server(database, refused)

            assert not outcome.ok and not outcome.ends_run
        assert connect_cards.of_session(database, "chat-1") == []


def test_a_custom_mcp_card_settles_on_a_connection_at_its_address_alone() -> None:
    with closing(connect()) as database:
        _add_server(database, "https://mcp.runbooks.example.com/mcp")
        custom_mcp.save(
            database,
            name="Other",
            url="https://mcp.other.example.com/mcp",
            auth="anonymous",
            tools=[],
            now=1005,
        )
        assert connect_cards.answered(database) == []

        custom_mcp.save(
            database,
            name="Runbooks",
            url="https://mcp.runbooks.example.com/mcp",
            auth="anonymous",
            tools=[],
            now=1006,
        )

        [card] = connect_cards.answered(database)
        assert card.server_url == "https://mcp.runbooks.example.com/mcp"


def test_the_connect_card_reaches_any_app_on_the_connectors_page() -> None:
    description = SCHEMA["description"]

    assert isinstance(description, str)
    assert "This works for any app on the Connectors page" in description
    assert "unfinished requested deliverable needs" in description
    assert "optional improvement" in description
    assert "deliver independent findings and preparation" in description


def _with_linear(database: Connection) -> ToolContext:
    create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=1)
    save_connection(
        database,
        provider="linear",
        address="sasha@example.com",
        name="Sasha",
        scopes=(),
        now=1,
        workspace=Workspace("w1", "Sasha Atlas app", "sasha-atlas-app"),
    )
    app = OAuthApp("linear", "Linear", "id", "secret", "https://a", "https://t", ("read",))
    return ToolContext(
        "chat-1",
        MemoryStore(),
        database,
        services=ServiceContext(providers=Providers(Provider(app, httpx.AsyncClient()))),
        run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
        catalog=CatalogContext(offered=frozenset({"AskToConnect"})),
    )


def _asked(context: ToolContext, **target: str) -> ToolOutcome:
    return asyncio.run(
        dispatch(
            "AskToConnect",
            json.dumps({"connector": "linear", "why": "to read ESO-103", **target}),
            context,
            offered=frozenset({"AskToConnect"}),
        )
    )


def test_an_app_connected_to_another_workspace_gets_a_card_for_the_one_the_work_needs() -> None:
    with closing(connect()) as database:
        outcome = _asked(_with_linear(database), workspace="Esoteria")

        assert outcome.ok and outcome.ends_run
        [card] = connect_cards.of_session(database, "chat-1")
        assert (card.target_account, card.target_workspace) == ("", "Esoteria")


def test_a_target_a_connection_already_reaches_is_refused_and_named() -> None:
    with closing(connect()) as database:
        outcome = _asked(_with_linear(database), workspace="sasha atlas app")

        assert not outcome.ok
        assert "already connected as sasha@example.com in Sasha Atlas app" in outcome.output
        assert connect_cards.of_session(database, "chat-1") == []


def test_an_app_already_connected_says_how_to_ask_for_another_account() -> None:
    with closing(connect()) as database:
        outcome = _asked(_with_linear(database))

        assert not outcome.ok
        assert "Linear is already connected: use it." in outcome.output
        assert "name the account or workspace it needs" in outcome.output


def _asked_at(context: ToolContext, at: float, call: str, **target: str) -> ToolOutcome:
    when = datetime.fromtimestamp(at, UTC)
    return asyncio.run(
        dispatch(
            "ask_to_connect",
            json.dumps({"connector": "linear", "why": "to read ESO-103", **target}),
            replace(
                context, clock=lambda: when, run_state=replace(context.run_state, tool_call_id=call)
            ),
            offered=frozenset({"ask_to_connect"}),
        )
    )


def test_a_waiting_card_is_not_raised_again_in_the_same_chat() -> None:
    with closing(connect()) as database:
        context = _with_linear(database)
        first = _asked_at(context, 1000, "ask-1", workspace="Esoteria")
        again = _asked_at(context, 1600, "ask-2", workspace="Esoteria")

        assert first.ok and again.ok
        assert [card.tool_call_id for card in connect_cards.of_session(database, "chat-1")] == [
            "ask-1"
        ]
        said = json.loads(again.output)
        assert said["connect_card"] is None
        assert said["message"] == "The card to connect Linear is already showing in this chat."
        assert "Don't ask for it again" in said["next"]


def test_the_users_own_words_asking_to_reconnect_raise_it_again() -> None:
    with closing(connect()) as database:
        context = _with_linear(database)
        _asked_at(context, 1000, "ask-1", workspace="Esoteria")
        add_message(
            database, "chat-1", Message("user", "Can you reconnect Linear for me?"), now=1200
        )

        _asked_at(context, 1300, "ask-2", workspace="Esoteria")

        assert len(connect_cards.of_session(database, "chat-1")) == 2


def test_a_card_older_than_half_an_hour_or_for_another_workspace_holds_nothing() -> None:
    with closing(connect()) as database:
        context = _with_linear(database)
        _asked_at(context, 1000, "ask-1", workspace="Esoteria")
        _asked_at(context, 1100, "ask-2", workspace="Acme")
        _asked_at(context, 1000 + 31 * 60, "ask-3", workspace="Esoteria")

        assert [card.tool_call_id for card in connect_cards.of_session(database, "chat-1")] == [
            "ask-1",
            "ask-2",
            "ask-3",
        ]


def test_ask_to_connect_warns_instead_of_looping_on_account_restricted_or_admin_blocked() -> None:
    from atlas.store.connections import mark_needs_reconnect

    with closing(connect()) as database:
        create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=1)
        saved = save_connection(
            database,
            provider="google",
            address="sasha@example.com",
            name="Sasha",
            scopes=(),
            now=1,
        )
        mark_needs_reconnect(
            database, saved, "Google restricted this account.", reason="account_restricted", now=2
        )
        app = OAuthApp("google", "Google", "id", "secret", "https://a", "https://t", ())
        context = ToolContext(
            "chat-1",
            MemoryStore(),
            database,
            services=ServiceContext(providers=Providers(Provider(app, httpx.AsyncClient()))),
            run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
            catalog=CatalogContext(offered=frozenset({"AskToConnect"})),
        )
        outcome = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"connector": "google", "why": "to read Gmail"}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )

        assert outcome.ok and not outcome.ends_run
        said = json.loads(outcome.output)
        assert said["connect_card"] is None
        assert said["sign_out_reason"] == "account_restricted"
        assert "don't keep retrying" in said["next"].lower()
        assert connect_cards.of_session(database, "chat-1") == []


def test_ask_to_connect_mentions_blocked_scopes_instead_of_raising_connect_card() -> None:
    with closing(connect()) as database:
        create_session(database, "chat-1", source="chat", model="gpt-6-luna", now=1)
        save_connection(
            database,
            provider="google",
            address="sasha@example.com",
            name="Sasha",
            scopes=("https://www.googleapis.com/auth/gmail.modify",),
            now=1,
            blocked_scopes=("https://www.googleapis.com/auth/calendar",),
        )
        app = OAuthApp("google", "Google", "id", "secret", "https://a", "https://t", ())
        context = ToolContext(
            "chat-1",
            MemoryStore(),
            database,
            services=ServiceContext(providers=Providers(Provider(app, httpx.AsyncClient()))),
            run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
            catalog=CatalogContext(offered=frozenset({"AskToConnect"})),
        )
        outcome = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"connector": "google", "why": "to read Calendar"}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )

        assert not outcome.ok
        assert "did not grant Calendar" in outcome.output
        assert "Connectors settings" in outcome.output
        assert connect_cards.of_session(database, "chat-1") == []


def test_empty_query_with_connector_is_refused_and_non_string_query_is_refused() -> None:
    with closing(connect()) as database:
        context = ToolContext(
            "chat-1",
            MemoryStore(),
            database,
            services=ServiceContext(providers=Providers()),
            run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
            catalog=CatalogContext(offered=frozenset({"AskToConnect"})),
        )
        both = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"query": "", "connector": "hubspot"}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )
        bad_type = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"query": 42}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )

        assert not both.ok and not both.ends_run
        assert "not both" in both.output
        assert not bad_type.ok and not bad_type.ends_run


def test_empty_query_handles_single_and_zero_available_suggestions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.store.connections import mark_needs_reconnect
    from atlas.tools import connectable_apps

    def _only_notion(_ctx: ToolContext, provider: str) -> bool:
        return provider == "notion"

    def _none_offered(_ctx: ToolContext, _provider: str) -> bool:
        return False

    with closing(connect()) as database:
        context = ToolContext(
            "chat-1",
            MemoryStore(),
            database,
            services=ServiceContext(providers=Providers()),
            run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
            catalog=CatalogContext(offered=frozenset({"AskToConnect"})),
        )

        monkeypatch.setattr(connectable_apps, "offered", _only_notion)
        one = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"query": ""}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )
        one_data = json.loads(one.output)
        assert one.ok and not one.ends_run
        assert [match["id"] for match in one_data["matches"]] == ["notion"]
        assert "one short line" in one_data["next"]
        assert "AskUserQuestion" not in one_data["next"]

        notion_conn = save_connection(
            database, provider="notion", address="sasha@example.com", name="Sasha", scopes=(), now=1
        )
        mark_needs_reconnect(
            database, notion_conn, "Notion sign-in expired.", reason="expired", now=2
        )
        one_reconnect = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"query": ""}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )
        one_reconnect_data = json.loads(one_reconnect.output)
        assert one_reconnect_data["matches"][0]["connected"] == "needs_reconnect"
        assert "reconnect" in one_reconnect_data["next"].lower()
        assert "one short line" in one_reconnect_data["next"]

        monkeypatch.setattr(connectable_apps, "offered", _none_offered)
        zero = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"query": ""}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )
        zero_data = json.loads(zero.output)
        assert zero.ok and not zero.ends_run
        assert zero_data["matches"] == []
        assert zero_data["message"]


def test_empty_query_with_microsoft_connected_excludes_google_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.tools import connectable_apps

    def _all_offered(_ctx: ToolContext, _provider: str) -> bool:
        return True

    with closing(connect()) as database:
        context = ToolContext(
            "chat-1",
            MemoryStore(),
            database,
            services=ServiceContext(providers=Providers()),
            run_state=RunContext(trigger="chat", tool_call_id="ask-1"),
            catalog=CatalogContext(offered=frozenset({"AskToConnect"})),
        )
        monkeypatch.setattr(connectable_apps, "offered", _all_offered)
        save_connection(
            database,
            provider="microsoft",
            address="sasha@contoso.com",
            name="Sasha",
            scopes=(),
            now=3,
        )
        save_connection(
            database, provider="slack", address="sasha@contoso.com", name="Sasha", scopes=(), now=4
        )
        save_connection(
            database,
            provider="hubspot",
            address="sasha@contoso.com",
            name="Sasha",
            scopes=(),
            now=5,
        )
        ms_suggested = asyncio.run(
            dispatch(
                "AskToConnect",
                json.dumps({"query": ""}),
                context,
                offered=frozenset({"AskToConnect"}),
            )
        )
        ms_ids = [match["id"] for match in json.loads(ms_suggested.output)["matches"]]
        assert "google" not in ms_ids and "microsoft" not in ms_ids
        assert ms_ids == ["notion", "linear", "apollo"]


def test_companions_for_excludes_connected_blocked_suite_peers_and_unavailable() -> None:
    from atlas.store.connections import mark_needs_reconnect
    from atlas.tools import connectable_apps

    with closing(connect()) as database:
        save_connection(
            database,
            provider="microsoft",
            address="sasha@contoso.com",
            name="Sasha",
            scopes=(),
            now=1,
        )
        blocked_slack = save_connection(
            database, provider="slack", address="sasha@contoso.com", name="Sasha", scopes=(), now=2
        )
        mark_needs_reconnect(
            database, blocked_slack, "Admin blocked", reason="admin_blocked", now=3
        )
        providers = Providers(
            Provider(
                OAuthApp("google", "Google", "id", "s", "https://a", "https://t", ()),
                httpx.AsyncClient(),
            ),
            Provider(
                OAuthApp("slack", "Slack", "id", "s", "https://a", "https://t", ()),
                httpx.AsyncClient(),
            ),
            Provider(
                OAuthApp("apollo", "Apollo", "id", "s", "https://a", "https://t", ()),
                httpx.AsyncClient(),
            ),
        )

        assert [
            cid for cid, _, _ in connectable_apps.companions_for(database, "hubspot", providers)
        ] == ["apollo"]
        assert connectable_apps.companions_for(database, "custom_mcp", providers) == []
