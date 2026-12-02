"""Selected mail inboxes and tenant knowledge reads through the public engine socket."""

import asyncio
import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, assemble_tools, capability_names, dispatch
from tests.api.apollo_chat import run_tool
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

type Json = dict[str, Any]


class MailKnowledgeApis:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.replies: dict[tuple[str, str], tuple[int, Json]] = {}

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if reply := self.replies.get((request.method, str(request.url))):
            return httpx.Response(reply[0], json=reply[1])
        if request.url == "https://api.agentmail.eu/v0/inboxes/sales@agentmail.eu":
            assert request.headers["authorization"] == "Bearer inbox-key"
            return httpx.Response(
                200,
                json={"inbox_id": "sales@agentmail.eu", "email": "sales@agentmail.eu"},
            )
        if request.url == "https://acme-be.glean.com/rest/api/v1/people":
            assert request.headers["authorization"] == "Bearer user-key"
            assert "x-glean-actas" not in request.headers
            assert json.loads(request.content) == {"fallbackToAuthenticatedIdentity": True}
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "name": "Priya Rao",
                            "obfuscatedId": "person-42",
                            "identityOnly": True,
                            "metadata": {"email": "priya@acme.com"},
                        }
                    ]
                },
            )
        raise AssertionError(f"Unexpected vendor request: {request.method} {request.url}")


def mail_knowledge_providers(vendor: MailKnowledgeApis) -> Providers:
    """External HTTP boundary for the socket tests and throwaway app verification."""
    http = httpx.AsyncClient(transport=httpx.MockTransport(vendor.answer))
    return Providers(
        *(Provider(OAuthApp(p, p, "", "", "", "", ()), http) for p in ("agentmail", "glean"))
    )


@pytest.fixture
def mail_knowledge_engine(fake_openai: FakeOpenAI) -> Iterator[tuple[Rpc, MailKnowledgeApis]]:
    vendor = MailKnowledgeApis()
    providers = mail_knowledge_providers(vendor)
    with (
        rep_client(
            create_app(openai=fake_openai.client(), providers=providers, run_briefs=False)
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        yield Rpc(socket), vendor


def connect_mail(rpc: Rpc) -> Json:
    """Connect an inbox-scoped key without demanding organization-wide permissions."""
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "agentmail",
            "key": "inbox-key",
            "settings": {"region": "eu", "inbox": "sales@agentmail.eu"},
        },
    )
    assert added["refused"] is None, added
    return added["connection"]


def test_mail_connection_verifies_only_the_selected_regional_inbox_and_loads_its_guide(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], fake_openai: FakeOpenAI
) -> None:
    rpc, vendor = mail_knowledge_engine
    connected = connect_mail(rpc)
    assert connected["provider"] == "agentmail"
    assert [str(r.url) for r in vendor.requests] == [
        "https://api.agentmail.eu/v0/inboxes/sales@agentmail.eu"
    ]
    found, _ = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "agentmail", "query": "messages"}
    )
    assert found["usage_guides"]["agentmail"] == "using-agentmail"
    assert any(a["action"] == "list_messages" for a in found["actions"])


def connect_glean(rpc: Rpc, tenant: str = "https://acme-be.glean.com") -> Json:
    """Connect the token's authenticated self, including the provider's SSO fallback."""
    added = rpc.call(
        "connection.add_key",
        {"connector": "glean", "key": "user-key", "settings": {"tenant": tenant}},
    )
    assert added["refused"] is None, added
    return added["connection"]


def test_glean_connection_uses_actual_self_identity_without_email_lookup_or_impersonation(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], fake_openai: FakeOpenAI
) -> None:
    rpc, vendor = mail_knowledge_engine
    connected = connect_glean(rpc)
    assert connected["address"] == "priya@acme.com"
    assert connected["name"] == "Priya Rao"
    assert len(vendor.requests) == 1
    found, _ = run_tool(fake_openai, rpc, "SearchAppActions", {"app": "glean", "query": "search"})
    assert found["usage_guides"]["glean"] == "using-glean"
    assert any(a["action"] == "search" for a in found["actions"])


@pytest.mark.parametrize(
    "tenant",
    [
        "http://acme-be.glean.com",
        "https://acme-be.glean.com.evil.example",
        "https://attacker@acme-be.glean.com",
        "https://acme-be.glean.com:8443",
        "https://acme-be.glean.com/rest/api/v1",
        "https://acme-be.glean.com?key=hidden",
        "https://127.0.0.1",
    ],
)
def test_glean_refuses_untrusted_tenants_without_sending_the_private_token(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], tenant: str
) -> None:
    rpc, vendor = mail_knowledge_engine
    added = rpc.call(
        "connection.add_key",
        {"connector": "glean", "key": "user-key", "settings": {"tenant": tenant}},
    )
    assert added["connection"] is None and added["refused"]
    assert vendor.requests == []


@pytest.mark.parametrize(
    "answer",
    [
        {"results": []},
        {"results": [{"name": "Priya", "obfuscatedId": "a"}, {"name": "Sam", "obfuscatedId": "b"}]},
        {"results": [{"name": "Priya"}]},
    ],
)
def test_glean_missing_or_ambiguous_authenticated_identity_does_not_connect(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], answer: Json
) -> None:
    rpc, vendor = mail_knowledge_engine
    vendor.replies[("POST", "https://acme-be.glean.com/rest/api/v1/people")] = (200, answer)
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "glean",
            "key": "user-key",
            "settings": {"tenant": "https://acme-be.glean.com"},
        },
    )
    assert added["connection"] is None and added["refused"]
    assert rpc.call("connection.list")["connections"] == []


def test_glean_search_preserves_query_cursor_source_failures_and_document_errors(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], fake_openai: FakeOpenAI
) -> None:
    rpc, vendor = mail_knowledge_engine
    connect_glean(rpc)
    vendor.replies[("POST", "https://acme-be.glean.com/rest/api/v1/search")] = (
        200,
        {
            "results": [{"document": {"id": "doc-42", "title": "Acme renewal"}}],
            "cursor": "next-page",
            "hasMoreResults": True,
            "errorInfo": {"federatedSearchRateLimitError": True},
        },
    )
    arguments = {
        "query": "Acme renewal",
        "pageSize": 5,
        "cursor": "page-two",
        "trackingToken": "tracking-42",
    }
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "glean", "action": "search", "arguments": arguments},
    )
    assert result["response"]["cursor"] == "next-page"
    assert result["response"]["errorInfo"]["federatedSearchRateLimitError"] is True
    sent = vendor.requests[-1]
    assert json.loads(sent.content) == arguments
    assert "x-glean-actas" not in sent.headers
    vendor.replies[("POST", "https://acme-be.glean.com/rest/api/v1/getdocuments")] = (
        200,
        {"documents": {"doc-42": {"error": "Permission denied"}}},
    )
    read, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "glean",
            "action": "get_documents",
            "arguments": {"documentSpecs": [{"id": "doc-42"}]},
        },
    )
    assert read["response"]["documents"]["doc-42"]["error"] == "Permission denied"
    assert json.loads(vendor.requests[-1].content) == {
        "documentSpecs": [{"id": "doc-42"}],
        "includeFields": ["DOCUMENT_CONTENT"],
    }


@pytest.mark.parametrize(
    "arguments",
    [
        {
            "query": "Acme",
            "requestOptions": {"facetBucketSize": 5, "authTokens": [{"accessToken": "external"}]},
        },
        {"query": "Acme", "headers": {"X-Glean-ActAs": "someone@acme.com"}},
        {"query": "Acme", "sessionInfo": {"sessionId": "another-user"}},
    ],
)
def test_glean_rejects_extra_authentication_or_session_fields_before_request(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], fake_openai: FakeOpenAI, arguments: Json
) -> None:
    rpc, vendor = mail_knowledge_engine
    connect_glean(rpc)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "glean", "action": "search", "arguments": arguments},
    )
    assert "error" in result
    assert len(vendor.requests) == 1


def test_mail_reads_continue_only_within_the_bound_inbox(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], fake_openai: FakeOpenAI
) -> None:
    rpc, vendor = mail_knowledge_engine
    connect_mail(rpc)
    url = "https://api.agentmail.eu/v0/inboxes/sales@agentmail.eu/messages?limit=5&page_token=next-mail"
    vendor.replies[("GET", url)] = (
        200,
        {"messages": [{"message_id": "mail-42"}], "next_page_token": "next-2"},
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "agentmail",
            "action": "list_messages",
            "arguments": {"limit": 5, "page_token": "next-mail"},
        },
    )
    assert result["response"]["messages"] == [{"message_id": "mail-42"}]
    assert result["response"]["next_page_token"] == "next-2"
    refused, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "agentmail",
            "action": "get_message",
            "arguments": {"inbox_id": "another@agentmail.eu", "message_id": "mail-42"},
        },
    )
    assert "error" in refused and len(vendor.requests) == 2


def test_mail_creates_an_unscheduled_draft_with_explicit_saved_content(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], fake_openai: FakeOpenAI
) -> None:
    rpc, vendor = mail_knowledge_engine
    connect_mail(rpc)
    url = "https://api.agentmail.eu/v0/inboxes/sales@agentmail.eu/drafts"
    vendor.replies[("POST", url)] = (
        200,
        {"inbox_id": "sales@agentmail.eu", "draft_id": "draft-42"},
    )
    arguments = {
        "to": ["priya@acme.com"],
        "subject": "Renewal",
        "text": "Hello Priya",
        "client_id": "draft-request-42",
    }
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "agentmail", "action": "create_draft", "arguments": arguments},
    )
    assert result["response"]["draft_id"] == "draft-42"
    assert json.loads(vendor.requests[-1].content) == arguments
    assert "idempotency-key" not in vendor.requests[-1].headers


@pytest.mark.parametrize(
    "state",
    [{"send_status": "sending"}, {"send_status": "scheduled"}, {"send_at": "2027-01-01T00:00:00Z"}],
)
def test_mail_scheduled_or_sending_draft_is_not_edited(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], fake_openai: FakeOpenAI, state: Json
) -> None:
    rpc, vendor = mail_knowledge_engine
    connect_mail(rpc)
    url = "https://api.agentmail.eu/v0/inboxes/sales@agentmail.eu/drafts/draft-42"
    vendor.replies[("GET", url)] = (
        200,
        {"inbox_id": "sales@agentmail.eu", "draft_id": "draft-42", **state},
    )
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {
            "app": "agentmail",
            "action": "update_draft",
            "arguments": {"draft_id": "draft-42", "text": "Changed text"},
        },
    )
    assert "scheduled or sending" in result["error"]
    assert not any(r.method == "PATCH" for r in vendor.requests)


@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        (
            "create_draft",
            {
                "to": ["p@acme.com"],
                "subject": "Hi",
                "text": "Hello",
                "send_at": "2027-01-01T00:00:00Z",
            },
        ),
        ("reply_message", {"message_id": "mail-42", "text": "Hello"}),
        (
            "reply_message",
            {"message_id": "mail-42", "to": ["p@acme.com"], "text": "Hello", "reply_all": True},
        ),
        (
            "send_message",
            {
                "to": ["p@acme.com"],
                "subject": "Hi",
                "text": "Hello",
                "headers": {"Idempotency-Key": "untrusted"},
            },
        ),
    ],
)
def test_mail_rejects_implicit_sends_or_unreviewed_fields_before_submission(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis],
    fake_openai: FakeOpenAI,
    action: str,
    arguments: Json,
) -> None:
    rpc, vendor = mail_knowledge_engine
    connect_mail(rpc)
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "agentmail", "action": action, "arguments": arguments},
    )
    assert "error" in result and len(vendor.requests) == 1


@pytest.mark.parametrize("action", ["send_message", "reply_message"])
def test_mail_send_waits_for_exact_card_and_uses_protected_retry_identity(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], fake_openai: FakeOpenAI, action: str
) -> None:
    rpc, vendor = mail_knowledge_engine
    connect_mail(rpc)
    arguments: Json = {"to": ["priya@acme.com"], "text": "Hello Priya"}
    if action == "send_message":
        arguments["subject"] = "Renewal"
        path = "/messages/send"
    else:
        arguments["message_id"] = "mail-42"
        path = "/messages/mail-42/reply"
    vendor.replies[("POST", "https://api.agentmail.eu/v0/inboxes/sales@agentmail.eu" + path)] = (
        200,
        {"message_id": "sent-42", "thread_id": "thread-42"},
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "agentmail", "action": action, "arguments": arguments},
            call_id="mail-send",
        )
    )
    fake_openai.reply("Please review the exact email.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send this exact email to Priya"))
    assert not any(r.method == "POST" for r in vendor.requests)
    assert card["kind"] == "tool.action"
    lines = {line["label"]: line["value"] for line in card["tool_action"]["lines"]}
    assert lines["To"] == "priya@acme.com" and lines["Text"] == "Hello Priya"
    if action == "send_message":
        assert lines["Subject"] == "Renewal"
    decide(rpc, card, "approve")
    finished = updates_until_settled(rpc)[-1]
    assert finished["status"] == "sent", finished
    [sent] = [r for r in vendor.requests if r.method == "POST"]
    assert sent.headers["idempotency-key"]
    assert sent.headers["authorization"] == "Bearer inbox-key"
    expected = {k: v for k, v in arguments.items() if k != "message_id"}
    if action == "reply_message":
        expected |= {"reply_all": False, "cc": [], "bcc": []}
    assert json.loads(sent.content) == expected


@pytest.mark.parametrize(
    ("provider", "setting", "changed"),
    [
        ("agentmail", "inbox", "other@agentmail.eu"),
        ("glean", "tenant", "https://other-be.glean.com"),
    ],
)
def test_mail_and_knowledge_identity_settings_require_reconnection(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], provider: str, setting: str, changed: str
) -> None:
    rpc, vendor = mail_knowledge_engine
    connected = connect_mail(rpc) if provider == "agentmail" else connect_glean(rpc)
    with pytest.raises(RpcError):
        rpc.call(
            "connection.update", {"connection_id": connected["id"], "settings": {setting: changed}}
        )
    assert len(vendor.requests) == 1


@pytest.mark.parametrize("toolset", ["chat", "child", "compose", "routine"])
@pytest.mark.parametrize(
    ("provider", "action"), [("agentmail", "get_inbox"), ("glean", "get_self")]
)
def test_mail_and_knowledge_guides_and_reads_respect_shared_surface_account_limits(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis], toolset: str, provider: str, action: str
) -> None:
    rpc, vendor = mail_knowledge_engine
    accounts = {"agentmail": connect_mail(rpc), "glean": connect_glean(rpc)}
    tools, catalog = assemble_tools(toolset)
    offered = capability_names(tools, catalog)
    with closing(connect()) as database:
        context = ToolContext(
            "mail-knowledge-surfaces",
            MemoryStore(),
            database,
            providers=mail_knowledge_providers(vendor),
            offered=offered,
            tool_catalog=catalog,
            provider_connection_ids=frozenset({accounts[provider]["id"]}),
            trigger="compose" if toolset == "compose" else "chat",
        )
        found = asyncio.run(
            dispatch(
                "SearchAppActions",
                json.dumps({"app": provider, "query": action}),
                context,
                offered=offered,
            )
        )
        guide = json.loads(found.output)["usage_guides"][provider]
        loaded = asyncio.run(
            dispatch("Skill", json.dumps({"name": guide}), context, offered=offered)
        )
        assert loaded.ok
        before = len(vendor.requests)
        read = asyncio.run(
            dispatch(
                "RunAppAction",
                json.dumps({"app": provider, "action": action}),
                context,
                offered=offered,
            )
        )
        assert read.ok and "response" in json.loads(read.output), read.output
        wrong = "glean" if provider == "agentmail" else "agentmail"
        refused = asyncio.run(
            dispatch(
                "RunAppAction",
                json.dumps(
                    {"app": wrong, "action": "get_self" if wrong == "glean" else "get_inbox"}
                ),
                context,
                offered=offered,
            )
        )
        assert not refused.ok
        assert len(vendor.requests) == before + 1


def test_loading_mail_guide_cannot_enable_disabled_api_execution() -> None:
    tools, catalog = assemble_tools("child", {"Skill"})
    offered = capability_names(tools, catalog)
    with closing(connect()) as database:
        context = ToolContext(
            "narrow-mail", MemoryStore(), database, offered=offered, tool_catalog=catalog
        )
        loaded = asyncio.run(
            dispatch("Skill", '{"name":"using-agentmail"}', context, offered=offered)
        )
        assert loaded.ok
        refused = asyncio.run(
            dispatch(
                "RunAppAction",
                '{"app":"agentmail","action":"get_inbox"}',
                context,
                offered=offered,
            )
        )
        assert not refused.ok


def test_mail_key_check_refuses_an_inbox_other_than_the_one_selected(
    mail_knowledge_engine: tuple[Rpc, MailKnowledgeApis],
) -> None:
    rpc, vendor = mail_knowledge_engine
    vendor.replies[("GET", "https://api.agentmail.eu/v0/inboxes/sales@agentmail.eu")] = (
        200,
        {"inbox_id": "different@agentmail.eu"},
    )
    added = rpc.call(
        "connection.add_key",
        {
            "connector": "agentmail",
            "key": "inbox-key",
            "settings": {"region": "eu", "inbox": "sales@agentmail.eu"},
        },
    )
    assert added["connection"] is None and "inbox" in added["refused"]
    assert rpc.call("connection.list")["connections"] == []
