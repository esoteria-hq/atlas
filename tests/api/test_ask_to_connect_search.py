"""AskToConnect asked with words: the apps Atlas can connect that match, each connected or not and
available in this build or not, with no Connect card and the run carrying on (Grok's
add-connector catalog search), found by the service's name or what it does, offered exactly where
the Connectors page offers it."""

import time
from contextlib import closing
from typing import Any

import pytest

from atlas import paths
from atlas.integrations.providers import Provider
from atlas.store.connections import save_connection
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
    # No card: the model was called again after the search and its reply ended the run.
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
    paths.config_file().write_text("hosted_mcp:\n  enabled: [render]\n")

    sentry = _match(_search(fake_openai, rpc, "sentry errors"), "sentry")
    render = _match(_search(fake_openai, rpc, "render"), "render")

    assert (sentry["name"], sentry["available"]) == ("Sentry", "no")
    assert sentry["reason"] == "not available in this build"
    assert sentry["about"] == "Investigate application errors, issues and debugging context."
    assert (render["available"], render["connected"]) == ("yes", "no")
    assert "reason" not in render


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


# Live 2026-11-07 (trace d2028313) a search with these words for a follow-up email returned ten
# email finders and agent inboxes, neither Google nor Microsoft, and Atlas told the user email
# can't be connected where Connectors offered Connect Google.
MAIL_WORDS = "email gmail outlook inbox"
_MAILBOXES = ("google", "microsoft")


def _offering(fake_providers: dict[str, Provider], *offered: str) -> dict[str, Provider]:
    """The fakes of a server whose key file holds only `offered` of the mailboxes' clients."""
    return {
        name: provider
        for name, provider in fake_providers.items()
        if name not in _MAILBOXES or name in offered
    }


def _available(called: Called) -> dict[str, str]:
    return {match["id"]: match["available"] for match in called.result["matches"]}


def _agrees_with_connectors(rpc: Rpc, called: Called) -> None:
    """Every app the search found that the Connectors page lists is offered there exactly when the
    search says it is available."""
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
    # By what they do, as the user says it, not only by their products' names.
    for words in ("email", "mail", "inbox", "calendar", "meetings"):
        found = _available(_search(fake_openai, rpc, words))
        assert (found.get("google"), found.get("microsoft")) == ("yes", "yes"), words


def test_a_search_says_to_ask_which_when_several_fit_and_the_user_named_none(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # Grok Bot asks "in one widget first only when the user named no service and several plugins
    # fit (Gmail or Outlook, ...)" (~/code/atlas-studies/grokbot/skills/managed/add-connector/
    # SKILL.md:18).
    searched = _search(fake_openai, rpc, "email")

    # In a chat a question is a SendToUser widget; AskUserQuestion isn't the chat's.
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
