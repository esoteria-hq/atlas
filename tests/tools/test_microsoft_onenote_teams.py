"""Tests for Microsoft tenant/scope modes, dedicated OneNote 11-tool suite, and Teams tools."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, cast

import httpx
import pytest

from atlas.integrations.microsoft import (
    MICROSOFT_ACCOUNT_KINDS,
    MICROSOFT_SCOPES,
    MICROSOFT_TEAMS_CHAT_SCOPES,
    microsoft_app,
    products,
    scopes_for,
    tenant_authority,
)
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.memory.store import MemoryStore
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.tools import action_review, microsoft_onenote, microsoft_teams
from atlas.tools.action_decision import edits, floor, levels, sends
from atlas.tools.registry import (
    Account,
    ActionContext,
    DecisionContext,
    ServiceContext,
    ToolContext,
    action_card,
    declaration,
    dispatch,
    effects,
    needs_of,
)
from atlas.tools.untrusted import FROM_THE_WEB

pytestmark = pytest.mark.anyio

type Json = dict[str, Any]


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as db:
        yield db


def _make_context(
    database: sqlite3.Connection,
    handler: Any,
    *,
    scopes: tuple[str, ...] = MICROSOFT_SCOPES,
    address: str = "alex@contoso.com",
    connect_account: bool = True,
) -> tuple[ToolContext, list[httpx.Request]]:
    recorded: list[httpx.Request] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        recorded.append(request)
        return handler(request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(transport_handler))
    providers = Providers(Provider(microsoft_app("cid", "csec"), http))
    if connect_account:
        conn = save_connection(
            database,
            provider="microsoft",
            address=address,
            name="Alex Contoso",
            scopes=scopes,
            now=1_700_000_000.0,
        )
        save_tokens(
            conn.id,
            Tokens(
                "ms-access-token",
                "ms-refresh-token",
                expires_at=4_102_444_800.0,
                scopes=scopes,
            ),
        )
    context = ToolContext(
        "m365-test",
        MemoryStore(),
        database,
        clock=lambda: datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        services=ServiceContext(providers=providers),
    )
    return context, recorded


def test_microsoft_app_backwards_compatible_defaults() -> None:
    app = microsoft_app("client-1", "secret-1")

    assert app.provider == "microsoft"
    assert app.client_id == "client-1"
    assert app.client_secret == "secret-1"
    assert app.authorize_url == "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
    assert app.token_url == "https://login.microsoftonline.com/common/oauth2/v2.0/token"
    assert app.scopes == MICROSOFT_SCOPES


@pytest.mark.parametrize("kind", MICROSOFT_ACCOUNT_KINDS)
def test_microsoft_tenant_authority_modes(kind: Any) -> None:
    authority = tenant_authority(kind)
    app = microsoft_app("cid", "csec", account_kind=kind)

    assert authority == f"https://login.microsoftonline.com/{kind}"
    assert app.authorize_url == f"{authority}/oauth2/v2.0/authorize"
    assert app.token_url == f"{authority}/oauth2/v2.0/token"


def test_microsoft_tenant_authority_rejects_invalid_kind() -> None:
    with pytest.raises(ValueError, match="account kind"):
        tenant_authority(cast(Any, "invalid"))


def test_microsoft_least_privilege_teams_chat_scopes() -> None:
    assert MICROSOFT_TEAMS_CHAT_SCOPES == (
        "openid",
        "profile",
        "email",
        "offline_access",
        "User.Read",
        "Chat.ReadWrite",
    )
    assert scopes_for("full") == MICROSOFT_SCOPES
    assert scopes_for("teams_chat") == MICROSOFT_TEAMS_CHAT_SCOPES

    app = microsoft_app("cid", "csec", scope_mode="teams_chat", account_kind="organizations")
    assert app.scopes == MICROSOFT_TEAMS_CHAT_SCOPES
    assert "/organizations/" in app.authorize_url
    assert products(app.scopes) == ["Teams"]

    with pytest.raises(ValueError, match="scope mode"):
        scopes_for(cast(Any, "unknown"))


def test_onenote_and_teams_export_tools_and_declarations() -> None:
    expected_onenote = (
        "ListOneNoteNotebooks",
        "ListOneNoteSectionGroups",
        "ListOneNoteSections",
        "ListOneNotePages",
        "GetOneNotePage",
        "SearchOneNotePages",
        "GetOneNotePageHtml",
        "CreateOneNoteNotebook",
        "CreateOneNoteSection",
        "CreateOneNotePage",
        "AppendOneNotePage",
    )
    expected_teams = (
        "ListTeams",
        "ListTeamsChannels",
        "ListTeamsChats",
        "ReadTeamsMessages",
        "SendTeamsMessage",
        "ReplyTeamsChannelMessage",
    )

    assert tuple(microsoft_onenote.TOOLS) == expected_onenote
    assert tuple(microsoft_teams.TOOLS) == expected_teams

    for name in expected_onenote:
        decl = declaration(name)
        assert decl is not None, f"{name} not registered"
        assert needs_of(name) == Account(None, provider="microsoft")
        assert decl.exposure.namespace == "microsoft"

    for name in expected_onenote[7:]:
        eff = effects(name)
        assert eff.scope_checked is True
        assert eff.review == "card"
        assert eff.acts is True
        assert action_card(name) is not None

    for name in expected_teams:
        decl = declaration(name)
        assert decl is not None, f"{name} not registered"
        assert needs_of(name) == Account(None, provider="microsoft")
        assert decl.exposure.namespace == "microsoft"

    for name in ("SendTeamsMessage", "ReplyTeamsChannelMessage"):
        eff = effects(name)
        assert eff.scope_checked is True
        assert eff.review == "card"
        assert eff.tells_people is True
        assert eff.acts is True
        assert action_card(name) is not None
        assert not edits.ordinary("tool.action", {"tool": name, "arguments": {"text": "hi"}})


async def test_onenote_hierarchy_read_tools(database: sqlite3.Connection) -> None:
    routes: dict[str, Json] = {
        "/v1.0/me/onenote/notebooks": {
            "value": [
                {
                    "id": "nb-1",
                    "displayName": "Work Notes",
                    "isDefault": True,
                    "isShared": False,
                    "userRole": "Owner",
                    "links": {"oneNoteWebUrl": {"href": "https://onenote.example/nb-1"}},
                }
            ]
        },
        "/v1.0/me/onenote/notebooks/nb-1/sectionGroups": {
            "value": [{"id": "sg-1", "displayName": "Projects"}]
        },
        "/v1.0/me/onenote/notebooks/nb-1/sections": {
            "value": [
                {
                    "id": "sec-1",
                    "displayName": "Q4",
                    "parentNotebook": {"id": "nb-1", "displayName": "Work Notes"},
                }
            ]
        },
        "/v1.0/me/onenote/sections/sec-1/pages": {
            "value": [{"id": "page-1", "title": "Launch Plan"}]
        },
    }

    def responder(request: httpx.Request) -> httpx.Response:
        payload = routes.get(request.url.path)
        return httpx.Response(200, json=payload) if payload is not None else httpx.Response(404)

    context, _ = _make_context(database, responder)

    nb = json.loads(await microsoft_onenote.list_notebooks({}, context))
    assert nb["notebooks"][0]["id"] == "nb-1"
    assert nb["notebooks"][0]["display_name"] == "Work Notes"
    assert nb["untrusted"] == FROM_THE_WEB

    sg = json.loads(await microsoft_onenote.list_section_groups({"notebook_id": "nb-1"}, context))
    assert sg["section_groups"][0]["id"] == "sg-1"

    sec = json.loads(await microsoft_onenote.list_sections({"notebook_id": "nb-1"}, context))
    assert sec["sections"][0]["id"] == "sec-1"

    pages = json.loads(await microsoft_onenote.list_pages({"section_id": "sec-1"}, context))
    assert pages["pages"][0]["id"] == "page-1"


async def test_onenote_page_content_and_search_tools(database: sqlite3.Connection) -> None:
    html_doc = (
        "<html><head><title>Launch Plan</title></head>"
        "<body><p id='p1'>Ship Friday.</p></body></html>"
    )

    def responder(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1.0/me/onenote/pages" and "$filter" in request.url.params:
            return httpx.Response(200, json={"value": [{"id": "page-1", "title": "Launch Plan"}]})
        if path == "/v1.0/me/onenote/pages/page-1":
            return httpx.Response(
                200,
                json={"id": "page-1", "title": "Launch Plan", "parentSection": {"id": "sec-1"}},
            )
        if path == "/v1.0/me/onenote/pages/page-1/content":
            return httpx.Response(200, text=html_doc, headers={"content-type": "text/html"})
        return httpx.Response(404)

    context, requests = _make_context(database, responder)

    page = json.loads(await microsoft_onenote.get_page({"page_id": "page-1"}, context))
    assert page["page"]["title"] == "Launch Plan"
    assert "Ship Friday." in page["page"]["text"]
    assert page["untrusted"] == FROM_THE_WEB

    found = json.loads(await microsoft_onenote.search_pages({"query": "launch"}, context))
    assert found["pages"][0]["id"] == "page-1"
    assert any(r.url.params.get("$filter") == "contains(tolower(title),'launch')" for r in requests)

    raw = json.loads(
        await microsoft_onenote.get_page_html({"page_id": "page-1", "include_ids": True}, context)
    )
    assert "<p id='p1'>Ship Friday.</p>" in raw["html"]
    assert raw["include_ids"] is True
    assert any(r.url.params.get("includeIDs") == "true" for r in requests)


async def test_onenote_four_mutating_tools_execute_and_escape_html(
    database: sqlite3.Connection,
) -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path == "/v1.0/me/onenote/notebooks":
            body = json.loads(request.content)
            return httpx.Response(201, json={"id": "nb-new", "displayName": body["displayName"]})
        if request.method == "POST" and path == "/v1.0/me/onenote/notebooks/nb-1/sections":
            body = json.loads(request.content)
            return httpx.Response(201, json={"id": "sec-new", "displayName": body["displayName"]})
        if request.method == "POST" and path == "/v1.0/me/onenote/sections/sec-1/pages":
            return httpx.Response(201, json={"id": "page-new", "title": "Spec <v1>"})
        if request.method == "PATCH" and path == "/v1.0/me/onenote/pages/page-1/content":
            return httpx.Response(204)
        return httpx.Response(404)

    context, requests = _make_context(database, responder)

    nb = json.loads(await microsoft_onenote.create_notebook({"display_name": "Roadmap"}, context))
    assert nb["notebook"]["id"] == "nb-new"

    sec = json.loads(
        await microsoft_onenote.create_section(
            {"notebook_id": "nb-1", "display_name": "Design"}, context
        )
    )
    assert sec["section"]["id"] == "sec-new"

    page = json.loads(
        await microsoft_onenote.create_page(
            {"section_id": "sec-1", "title": "Spec <v1>", "content": "Line 1\n<script>x</script>"},
            context,
        )
    )
    assert page["page"]["id"] == "page-new"
    create_req = [r for r in requests if r.url.path.endswith("/sections/sec-1/pages")][0]
    assert "application/xhtml+xml" in create_req.headers["content-type"]
    body_text = create_req.content.decode("utf-8")
    assert "&lt;script&gt;x&lt;/script&gt;" in body_text
    assert "<script>" not in body_text

    appended = json.loads(
        await microsoft_onenote.append_page(
            {"page_id": "page-1", "content": "Follow-up & notes"}, context
        )
    )
    assert appended["page_id"] == "page-1"
    patch_req = [r for r in requests if r.method == "PATCH"][0]
    patch_body = json.loads(patch_req.content)
    assert patch_body == [
        {"target": "body", "action": "append", "content": "<p>Follow-up &amp; notes</p>"}
    ]


async def test_onenote_refused_under_teams_chat_least_privilege_scopes(
    database: sqlite3.Connection,
) -> None:
    def empty_ok(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"value": []})

    context, requests = _make_context(
        database,
        empty_ok,
        scopes=MICROSOFT_TEAMS_CHAT_SCOPES,
    )

    result = json.loads(await microsoft_onenote.list_notebooks({}, context))

    assert "error" in result
    assert "OneNote" in result["error"]
    assert requests == []


async def test_teams_read_tools(database: sqlite3.Connection) -> None:
    routes: dict[str, Json] = {
        "/v1.0/me/joinedTeams": {
            "value": [{"id": "team-1", "displayName": "Engineering", "isArchived": False}]
        },
        "/v1.0/teams/team-1/channels": {
            "value": [{"id": "chan-1", "displayName": "General", "membershipType": "standard"}]
        },
        "/v1.0/me/chats": {
            "value": [
                {
                    "id": "chat-1",
                    "topic": "Release",
                    "chatType": "group",
                    "members": [{"displayName": "Alex"}, {"displayName": "Priya"}],
                }
            ]
        },
        "/v1.0/me/chats/chat-1/messages": {
            "value": [
                {
                    "id": "msg-1",
                    "createdDateTime": "2026-12-01T09:00:00Z",
                    "from": {"user": {"displayName": "Priya"}},
                    "body": {"contentType": "html", "content": "<p>Ready to ship?</p>"},
                }
            ]
        },
    }

    def responder(request: httpx.Request) -> httpx.Response:
        payload = routes.get(request.url.path)
        return httpx.Response(200, json=payload) if payload is not None else httpx.Response(404)

    context, requests = _make_context(database, responder, scopes=MICROSOFT_TEAMS_CHAT_SCOPES)

    teams = json.loads(await microsoft_teams.list_teams({}, context))
    assert teams["teams"][0]["id"] == "team-1"
    assert teams["untrusted"] == FROM_THE_WEB

    chans = json.loads(await microsoft_teams.list_channels({"team_id": "team-1"}, context))
    assert chans["channels"][0]["id"] == "chan-1"

    chats = json.loads(await microsoft_teams.list_chats({}, context))
    assert chats["chats"][0]["id"] == "chat-1"
    assert chats["chats"][0]["members"] == ["Alex", "Priya"]

    msgs = json.loads(await microsoft_teams.read_messages({"chat_id": "chat-1"}, context))
    assert msgs["messages"][0]["id"] == "msg-1"
    assert msgs["messages"][0]["from"] == "Priya"
    assert "Ready to ship?" in msgs["messages"][0]["text"]
    assert msgs["untrusted"] == FROM_THE_WEB
    assert len(requests) == 4


async def test_teams_send_and_reply_tools(database: sqlite3.Connection) -> None:
    routes: dict[str, Json] = {
        "/v1.0/chats/chat-1/messages": {
            "id": "msg-2",
            "createdDateTime": "2026-12-01T10:00:00Z",
        },
        "/v1.0/teams/team-1/channels/chan-1/messages/msg-1/replies": {
            "id": "reply-1",
            "createdDateTime": "2026-12-01T10:01:00Z",
        },
    }

    def responder(request: httpx.Request) -> httpx.Response:
        payload = routes.get(request.url.path) if request.method == "POST" else None
        return httpx.Response(201, json=payload) if payload is not None else httpx.Response(404)

    context, requests = _make_context(database, responder, scopes=MICROSOFT_TEAMS_CHAT_SCOPES)

    sent = json.loads(
        await microsoft_teams.send_message({"chat_id": "chat-1", "text": "Ship it!"}, context)
    )
    assert sent["message_id"] == "msg-2"

    reply = json.loads(
        await microsoft_teams.reply_channel_message(
            {
                "team_id": "team-1",
                "channel_id": "chan-1",
                "message_id": "msg-1",
                "text": "On it!",
            },
            context,
        )
    )
    assert reply["message_id"] == "reply-1"
    assert len(requests) == 2


async def test_teams_send_message_validates_destination(database: sqlite3.Connection) -> None:
    def ok_json(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    context, _ = _make_context(database, ok_json)

    missing = json.loads(await microsoft_teams.send_message({"text": "Hi"}, context))
    assert "error" in missing

    both = json.loads(
        await microsoft_teams.send_message(
            {"chat_id": "c1", "team_id": "t1", "channel_id": "ch1", "text": "Hi"}, context
        )
    )
    assert "error" in both


async def test_mutating_onenote_and_teams_tools_are_held_for_approval_on_dispatch(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def allow_level(_name: str, _args: Json, ctx: ToolContext) -> ToolContext:
        return ctx

    monkeypatch.setattr(levels, "_gate", allow_level)

    def created_x(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"id": "x"})

    create_session(database, "m365-test", source="chat", model="test-model", now=1_700_000_000.0)
    base, requests = _make_context(database, created_x)
    context = ToolContext(
        base.session_id,
        base.memory,
        database,
        clock=base.clock,
        services=base.services,
        decision=DecisionContext(prepare_review=action_review.prepare),
        action=ActionContext(permission_level="needs_approval"),
    )

    for tool_name, payload in (
        ("CreateOneNotePage", {"section_id": "sec-1", "title": "Notes", "content": "Hello"}),
        ("SendTeamsMessage", {"chat_id": "chat-1", "text": "Hello team"}),
        (
            "ReplyTeamsChannelMessage",
            {"team_id": "t-1", "channel_id": "c-1", "message_id": "m-1", "text": "Reply"},
        ),
    ):
        outcome = await dispatch(
            tool_name,
            json.dumps(payload),
            context,
            offered={tool_name},
        )
        assert outcome.ok, outcome.output
        parsed = json.loads(outcome.output)
        assert "approval_id" in parsed, f"{tool_name} bypassed approval card: {parsed}"

    assert requests == [], "No mutating Graph request may execute before approval"

    # Confirm Teams sends count as reaching people in Atlas's shared send policy.
    send_card = action_review.create_card(
        database,
        session_id=context.session_id,
        tool_call_id="tc-1",
        connection_id=None,
        account="alex@contoso.com",
        kind="tool.action",
        payload={"tool": "SendTeamsMessage", "arguments": {"chat_id": "c1", "text": "Hi"}},
        summary="Send a Teams message",
        now=1_700_000_000.0,
    )
    assert sends.reaches_people(send_card) is True
    assert floor.clear_of_floor("tool.action", send_card.payload) is True
