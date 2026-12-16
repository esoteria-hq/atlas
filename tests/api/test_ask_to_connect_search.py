"""AskToConnect asked with words."""

import time
from contextlib import closing
from typing import Any

import pytest

from atlas import config, paths
from atlas.integrations.providers import Provider
from atlas.store.connections import mark_needs_reconnect, save_connection
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.tool_runs import Called, run_tool
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def _search(fake_openai: FakeOpenAI, rpc: Rpc, query: str) -> Called:
    return run_tool(fake_openai, rpc, "AskToConnect", {"query": query})


def _match(called: Called, app_id: str) -> dict[str, Any]:
    return next(match for match in called.result["matches"] if match["id"] == app_id)


def test_words_find_notion_connected_or_not_with_no_card_and_the_run_carries_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    searched = _search(fake_openai, rpc, "notion")

    first = searched.result["matches"][0]
    assert (first["id"], first["name"], first["connected"]) == ("notion", "Notion", "no")
    assert first["about"] == "Only the pages you share"
    assert rpc.call("connect_card.list", {"session_id": searched.session_id})["cards"] == []
    assert len(fake_openai.requests) == 2
    [task] = rpc.call("task.list", {"session_id": searched.session_id})["tasks"]
    assert task["status"] == "completed"

    with closing(connect()) as database:
        save_connection(
            database, provider="notion", address="maya@acme.com", name="Maya", scopes=(), now=1
        )

    assert _match(_search(fake_openai, rpc, "notion"), "notion")["connected"] == "yes"


def test_a_hosted_app_switched_off_for_the_profile_is_found_but_not_available(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    config.serve_as("hosted")
    paths.config_file().write_text("hosted_mcp:\n  disabled: [sentry]\n")

    sentry = _match(_search(fake_openai, rpc, "sentry errors"), "sentry")
    gong = _match(_search(fake_openai, rpc, "gong calls"), "gong")
    render_search = _search(fake_openai, rpc, "render")
    render = _match(render_search, "render")

    assert (sentry["name"], sentry["available"]) == ("Sentry", "no")
    assert sentry["reason"] == "not available in this build"
    assert sentry["about"] == "Investigate application errors, issues and debugging context."
    assert (gong["name"], gong["available"]) == ("Gong", "no")
    assert gong["reason"] == "not available in this build"
    assert (render["available"], render["connected"]) == ("yes", "no")
    assert "reason" not in render
    assert "connects_on" not in render
    assert "Connectors page" not in render_search.result["next"]


def test_asking_for_an_enabled_hosted_preset_by_id_raises_an_inline_preset_card(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    paths.config_file().write_text("hosted_mcp:\n  enabled: [render]\n  disabled: [sentry]\n")
    fake_openai.reply(
        ToolCall(
            "AskToConnect",
            {"connector": "render", "why": "to inspect your Render services"},
            call_id="ask-render",
        )
    )
    fake_openai.reply("Connect Render and I'll check your services.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Check my Render service status")

    cards = [e["payload"]["card"] for e in events if e["type"] == "connect.card"]
    assert len(cards) == 1
    [card] = cards
    assert (card["connector"], card["name"], card["server_url"], card["reconnect"]) == (
        "custom_mcp",
        "Render",
        "https://mcp.render.com/mcp",
        False,
    )

    disabled = run_tool(
        fake_openai, rpc, "AskToConnect", {"connector": "sentry", "why": "to read Sentry issues"}
    )
    assert disabled.result["connect_card"] is None
    assert "can't be connected" in disabled.result["message"]


def test_asking_for_a_lost_native_or_preset_connection_sets_reconnect_true(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from atlas.store import custom_mcp
    from atlas.store.connections import find_connection

    paths.config_file().write_text("hosted_mcp:\n  enabled: [render]\n")
    with closing(connect()) as database:
        lost_native = save_connection(
            database, provider="hubspot", address="maya@acme.com", name="Maya", scopes=(), now=1
        )
        mark_needs_reconnect(
            database, lost_native, "HubSpot sign-in expired.", reason="expired", now=2
        )
        saved_mcp = custom_mcp.save(
            database,
            name="Render",
            url="https://mcp.render.com/mcp",
            auth="oauth",
            tools=[],
            now=1,
            preset_id="render",
        )
        mcp_conn = find_connection(database, saved_mcp.id)
        assert mcp_conn is not None
        mark_needs_reconnect(database, mcp_conn, "Render sign-in expired.", now=2)

    fake_openai.reply(
        ToolCall(
            "AskToConnect", {"connector": "hubspot", "why": "to read the deal"}, call_id="ask-hs"
        )
    )
    fake_openai.reply("Sign in again to HubSpot.")
    hs_session = rpc.call("session.create")["session_id"]
    hs_events = rpc.submit(hs_session, "Check HubSpot")
    [hs_card] = [e["payload"]["card"] for e in hs_events if e["type"] == "connect.card"]
    assert (hs_card["connector"], hs_card["reconnect"]) == ("hubspot", True)

    fake_openai.reply(
        ToolCall(
            "AskToConnect",
            {"connector": "render", "why": "to check Render"},
            call_id="ask-render-2",
        )
    )
    fake_openai.reply("Sign in again to Render.")
    render_session = rpc.call("session.create")["session_id"]
    render_events = rpc.submit(render_session, "Check Render")
    [render_card] = [e["payload"]["card"] for e in render_events if e["type"] == "connect.card"]
    assert (
        render_card["connector"],
        render_card["name"],
        render_card["connection_id"],
        render_card["reconnect"],
    ) == ("custom_mcp", "Render", saved_mcp.id, True)

    fake_openai.reply(
        ToolCall(
            "AskToConnect",
            {"server_url": "https://mcp.render.com/mcp", "why": "to inspect Render"},
            call_id="ask-render-url",
        )
    )
    fake_openai.reply("Sign in again to Render.")
    url_session = rpc.call("session.create")["session_id"]
    url_events = rpc.submit(url_session, "Check https://mcp.render.com/mcp")
    [url_card] = [e["payload"]["card"] for e in url_events if e["type"] == "connect.card"]
    assert (url_card["name"], url_card["connection_id"], url_card["reconnect"]) == (
        "Render",
        saved_mcp.id,
        True,
    )


def test_a_search_beside_a_connect_card_leaves_the_card_what_the_work_waits_on(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        "Connect HubSpot and I'll read the deal.",
        ToolCall(
            "AskToConnect", {"connector": "hubspot", "why": "to read the deal"}, call_id="ask"
        ),
        ToolCall("AskToConnect", {"query": "notes"}, call_id="find"),
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "What stage is the Acme deal at?")
    [card] = rpc.call("connect_card.list", {"session_id": session})["cards"]
    [waiting] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "answer")

    fake_openai.reply("Without HubSpot, I can't see the deal.")
    rpc.call("connect_card.not_now", {"card_id": card["id"]})

    deadline = time.monotonic() + HANG_GUARD
    while (resumed := rpc.call("task.list", {"session_id": session})["tasks"][0])[
        "status"
    ] != "completed":
        assert time.monotonic() < deadline, resumed
        time.sleep(0.02)
    assert resumed["id"] == waiting["id"]


def test_words_matching_nothing_say_so(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    searched = _search(fake_openai, rpc, "zzqx")

    assert searched.result["matches"] == []
    assert "No app" in searched.result["message"]


MAIL_WORDS = "email gmail outlook inbox"
_MAILBOXES = ("google", "microsoft")


def _offering(fake_providers: dict[str, Provider], *offered: str) -> dict[str, Provider]:
    return {
        name: provider
        for name, provider in fake_providers.items()
        if name not in _MAILBOXES or name in offered
    }


def _available(called: Called) -> dict[str, str]:
    return {match["id"]: match["available"] for match in called.result["matches"]}


def _agrees_with_connectors(rpc: Rpc, called: Called) -> None:
    offered = {c["id"]: c["offered"] for c in rpc.call("connector.list")["connectors"]}
    for match in called.result["matches"]:
        if match["id"] in offered:
            assert (match["available"] == "yes") == offered[match["id"]], match


def test_mail_words_find_google_and_microsoft_first_where_both_are_offered(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    searched = _search(fake_openai, rpc, MAIL_WORDS)

    assert [(match["id"], match["available"]) for match in searched.result["matches"][:2]] == [
        ("google", "yes"),
        ("microsoft", "yes"),
    ]
    _agrees_with_connectors(rpc, searched)
    for words in ("email", "mail", "inbox", "calendar", "meetings"):
        found = _available(_search(fake_openai, rpc, words))
        assert (found.get("google"), found.get("microsoft")) == ("yes", "yes"), words


def test_contacts_words_find_microsoft_but_not_google_whose_sign_in_holds_contacts_back(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    found = _available(_search(fake_openai, rpc, "contacts"))

    assert found.get("microsoft") == "yes"
    assert "google" not in found


def test_a_search_says_to_ask_which_when_several_fit_and_the_user_named_none(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    searched = _search(fake_openai, rpc, "email")

    assert "question widget" in searched.result["next"]
    assert "AskUserQuestion" not in searched.result["next"]


def test_the_mail_app_the_search_finds_first_is_the_one_its_connect_card_asks_for(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    searched = _search(fake_openai, rpc, MAIL_WORDS)
    first = searched.result["matches"][0]["id"]
    fake_openai.reply(
        ToolCall("AskToConnect", {"connector": first, "why": "to draft your email"}, call_id="ask")
    )
    fake_openai.reply("Connect Google and the draft goes on its card.")

    rpc.submit(searched.session_id, "Write a follow-up email to Priya about the security review")

    [card] = rpc.call("connect_card.list", {"session_id": searched.session_id})["cards"]
    assert (card["connector"], card["state"]) == ("google", "waiting")


class TestWhereOnlyGoogleIsOffered:
    @pytest.fixture
    def fake_providers(self, fake_providers: dict[str, Provider]) -> dict[str, Provider]:
        return _offering(fake_providers, "google")

    def test_mail_words_offer_google_first_and_find_microsoft_not_available(
        self, rpc: Rpc, fake_openai: FakeOpenAI
    ) -> None:
        searched = _search(fake_openai, rpc, MAIL_WORDS)

        found = _available(searched)
        assert searched.result["matches"][0]["id"] == "google"
        assert (found["google"], found["microsoft"]) == ("yes", "no")
        _agrees_with_connectors(rpc, searched)


class TestWhereNeitherIsOffered:
    @pytest.fixture
    def fake_providers(self, fake_providers: dict[str, Provider]) -> dict[str, Provider]:
        return _offering(fake_providers)

    def test_mail_words_offer_neither_google_nor_microsoft(
        self, rpc: Rpc, fake_openai: FakeOpenAI
    ) -> None:
        searched = _search(fake_openai, rpc, MAIL_WORDS)

        found = _available(searched)
        assert (found["google"], found["microsoft"]) == ("no", "no")
        _agrees_with_connectors(rpc, searched)

    def test_empty_query_skips_unoffered_providers(self, rpc: Rpc, fake_openai: FakeOpenAI) -> None:
        suggested = _search(fake_openai, rpc, "")

        ids = [match["id"] for match in suggested.result["matches"]]
        assert len(ids) == 3
        assert "google" not in ids and "microsoft" not in ids
        assert all(match["available"] == "yes" for match in suggested.result["matches"])
        _agrees_with_connectors(rpc, suggested)


def test_empty_query_on_empty_profile_suggests_up_to_three_popular_apps(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    suggested = _search(fake_openai, rpc, "")
    whitespace = _search(fake_openai, rpc, "   ")

    matches = suggested.result["matches"]
    assert [match["id"] for match in matches] == ["google", "microsoft", "slack"]
    assert [match["id"] for match in whitespace.result["matches"]] == [
        "google",
        "microsoft",
        "slack",
    ]
    assert all(
        (match["connected"], match["available"], match["reason"])
        == ("no", "yes", "commonly connected with Atlas")
        for match in matches
    )
    assert "question widget" in suggested.result["next"]
    assert "AskUserQuestion" not in suggested.result["next"]
    assert rpc.call("connect_card.list", {"session_id": suggested.session_id})["cards"] == []
    [task] = rpc.call("task.list", {"session_id": suggested.session_id})["tasks"]
    assert task["status"] == "completed"


def test_empty_query_suggests_companions_first_and_skips_suite_peer_of_connected_mail(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with closing(connect()) as database:
        save_connection(
            database, provider="google", address="maya@acme.com", name="Maya", scopes=(), now=1
        )

    suggested = _search(fake_openai, rpc, "")

    matches = suggested.result["matches"]
    assert [match["id"] for match in matches] == ["slack", "hubspot", "notion"]
    assert all(match["reason"] == "pairs with Google, which is connected" for match in matches)
    assert all(match["connected"] == "no" and match["available"] == "yes" for match in matches)

    with closing(connect()) as database:
        for provider in ("slack", "hubspot", "notion"):
            save_connection(
                database,
                provider=provider,
                address="maya@acme.com",
                name="Maya",
                scopes=(),
                now=2,
            )

    filled = _search(fake_openai, rpc, "")
    filled_ids = [match["id"] for match in filled.result["matches"]]
    assert "microsoft" not in filled_ids
    assert "google" not in filled_ids
    assert filled_ids == ["linear", "apollo", "github"]
    assert filled.result["matches"][0]["reason"] == "pairs with Slack, which is connected"
    assert filled.result["matches"][1]["reason"] == "pairs with HubSpot, which is connected"
    assert filled.result["matches"][2]["reason"] == "commonly connected with Atlas"


def test_empty_query_surfaces_reconnectable_app_but_excludes_stop_retrying(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with closing(connect()) as database:
        google_conn = save_connection(
            database, provider="google", address="maya@acme.com", name="Maya", scopes=(), now=1
        )
        mark_needs_reconnect(
            database, google_conn, "Google sign-in expired.", reason="expired", now=2
        )

    reconnectable = _search(fake_openai, rpc, "")
    first = reconnectable.result["matches"][0]
    assert (first["id"], first["connected"], first["available"]) == (
        "google",
        "needs_reconnect",
        "yes",
    )
    assert "reconnect" in reconnectable.result["next"].lower()
    assert "AskUserQuestion" not in reconnectable.result["next"]

    with closing(connect()) as database:
        mark_needs_reconnect(
            database,
            google_conn,
            "Google restricted this account.",
            reason="account_restricted",
            now=3,
        )

    blocked = _search(fake_openai, rpc, "")
    assert "google" not in [match["id"] for match in blocked.result["matches"]]
    assert [match["id"] for match in blocked.result["matches"]] == [
        "microsoft",
        "slack",
        "hubspot",
    ]


@pytest.mark.parametrize(
    ("alias", "expected"),
    [
        ("gcal", "google"),
        ("gsuite", "google"),
        ("o365", "microsoft"),
        ("m365", "microsoft"),
        ("jira", "atlassian"),
        ("confluence", "atlassian"),
        ("sfdc", "salesforce"),
        ("qbo", "quickbooks"),
        ("gh", "github"),
        ("whatsapp", "whatsapp_business"),
        ("waba", "whatsapp_business"),
        ("zoho", "zoho_crm"),
    ],
)
def test_common_aliases_find_their_connectors_first(
    rpc: Rpc, fake_openai: FakeOpenAI, alias: str, expected: str
) -> None:
    searched = _search(fake_openai, rpc, alias)
    matches = searched.result["matches"]
    assert matches, alias
    assert matches[0]["id"] == expected, (alias, matches[:3])
