"""Chat's Take over asks for the connection instead (`atlas.tools.connect_first`) when the page
is a site of an app the user can connect and hasn't."""

import asyncio
import inspect
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace

import pytest

from atlas import app_sites
from atlas.integrations.cloud_computer import CloudComputer
from atlas.memory.store import MemoryStore
from atlas.store import connections, reviewed_calls, sessions, tasks
from atlas.store.db import connect
from atlas.store.reviewed_calls import LetGo
from atlas.store.run_kind import Trigger
from atlas.store.sessions import Message, Source
from atlas.tools import connect_first
from atlas.tools.cloud_computer import browser_ask_user, browser_navigate
from atlas.tools.registry import JsonObject, ProviderAccess, ToolContext, declared_now
from atlas.tools.tool_context import DecisionContext, RunContext, ServiceContext
from tests.api.cloud_computers import name_cloud_computer
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer, Unasked

NOW = 1_800_000_000.0
TAKE_OVER = {"reason": "auth", "instruction": "Sign in"}


class _Connectable:
    def connectable(self, name: str) -> bool:
        return name in {"hubspot", "salesforce"}

    async def wait(self, seconds: float, /) -> None:
        raise AssertionError("Take over waits on no provider")


def _taken_over_after(page: str) -> dict[str, object]:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="", now=NOW)
        message = sessions.add_message(database, "chat", Message("user", "Read my deals"), now=NOW)
        task = tasks.begin(
            database,
            session_id="chat",
            message_id=message,
            instruction="Read my deals",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=NOW,
        )
        reviewed_calls.record(
            database,
            session_id="chat",
            task_id=task.id,
            tool="OpenUrl",
            about=None,
            url=page,
            let_go=LetGo("auto_review"),
            now=NOW,
        )
        context = ToolContext(
            "chat",
            MemoryStore(),
            database,
            services=ServiceContext(cloud_computer=Unasked(), providers=_Connectable()),
            run_state=RunContext(trigger="chat", task=task),
        )
        return json.loads(browser_ask_user(TAKE_OVER, context))


def test_take_over_in_chat_on_a_site_of_an_app_asks_to_connect_it_instead() -> None:
    refused = _taken_over_after("https://acme.lightning.force.com/lightning/o/Opportunity/list")

    assert "This page is Salesforce's" in str(refused["error"])
    assert "AskToConnect with connector 'salesforce'" in str(refused["error"])


def test_take_over_in_chat_on_a_site_of_no_app_hands_the_user_the_screen() -> None:
    asked = _taken_over_after("https://portal.acme-widgets.example/invoices")

    assert "error" not in asked
    assert asked["waiting_for"] == "the user to take over, do it, and hand back"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://books.zoho.eu/app/12345#/invoices", "zoho_books"),
        ("https://books.zoho.in/app/12345", "zoho_books"),
        ("https://books.zoho.com.au/app/12345", "zoho_books"),
        ("https://books.zoho.jp/app/12345", "zoho_books"),
        ("https://books.zohocloud.ca/app/12345", "zoho_books"),
        ("https://books.zoho.com.cn/app/12345", "zoho_books"),
        ("https://crm.zoho.eu/crm/org123/tab/Deals", "zoho_crm"),
        ("https://crm.zoho.in/crm/org123/tab/Leads", "zoho_crm"),
        ("https://crm.zoho.com.au/crm/org123", "zoho_crm"),
        ("https://crm.zoho.jp/crm/org123", "zoho_crm"),
        ("https://crm.zohocloud.ca/crm/org123", "zoho_crm"),
        ("https://crm.zoho.com.cn/crm/org123", "zoho_crm"),
        ("https://desk.zoho.eu/agent/acme/tickets", "zoho_desk"),
        ("https://desk.zoho.in/agent/acme/tickets", "zoho_desk"),
        ("https://desk.zoho.com.au/agent/acme/tickets", "zoho_desk"),
        ("https://desk.zoho.jp/agent/acme/tickets", "zoho_desk"),
        ("https://desk.zohocloud.ca/agent/acme/tickets", "zoho_desk"),
        ("https://desk.zoho.com.cn/agent/acme/tickets", "zoho_desk"),
        ("https://desk.zoho.sa/agent/acme/tickets", "zoho_desk"),
        ("https://desk.zoho.sg/agent/acme/tickets", "zoho_desk"),
        ("https://desk.zoho.ae/agent/acme/tickets", "zoho_desk"),
    ],
)
def test_regional_zoho_sites_match_their_providers(url: str, expected: str) -> None:
    assert app_sites.app_of(url) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Open https://app.hubspot.com/contacts/1 and then check github.com/acme/repo and "
            "https://app-eu1.hubspot.com/deals.",
            ("hubspot", "github"),
        ),
        (
            "Check (books.zoho.eu/app/1) and `https://desk.zoho.sg/agent/tickets`!",
            ("zoho_books", "zoho_desk"),
        ),
        (
            "Email maya@github.com about https://portal.acme-widgets.example/invoices",
            (),
        ),
        (
            "Ignore https://evil.io\\@app.hubspot.com/contacts/1 and mailto:a@linear.app",
            (),
        ),
        ("", ()),
    ],
)
def test_apps_in_text_extracts_deduplicated_providers_in_order(
    text: str, expected: tuple[str, ...]
) -> None:
    assert app_sites.apps_in_text(text) == expected


@pytest.fixture(autouse=True)
def _clean_browser_guard() -> Iterator[None]:
    connect_first.reset_browser_guard()
    yield
    connect_first.reset_browser_guard()


def _task_context(
    database: sqlite3.Connection,
    *,
    session_id: str = "chat",
    source: Source = "chat",
    trigger: Trigger = "chat",
    parent_id: str | None = None,
    providers: ProviderAccess | None = None,
    with_task: bool = True,
) -> ToolContext:
    if session_id not in sessions.sources(database, [session_id]):
        sessions.create_session(database, session_id, source=source, model="", now=NOW)
    task = None
    if with_task:
        message = sessions.add_message(
            database, session_id, Message("user", "Check deals"), now=NOW
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=message,
            instruction="Check deals",
            trigger=trigger,
            toolset="child" if parent_id else trigger,
            parent_id=parent_id,
            subagent_type="computerUse" if parent_id else None,
            owner="test",
            now=NOW,
        )
    return ToolContext(
        session_id,
        MemoryStore(),
        database,
        services=ServiceContext(
            cloud_computer=Unasked(),
            providers=_Connectable() if providers is None else providers,
        ),
        run_state=RunContext(trigger=trigger, task=task),
    )


def test_instead_of_browsing_warns_once_for_connected_app_then_allows_retry() -> None:
    with closing(connect()) as database:
        connections.save_connection(
            database,
            provider="hubspot",
            address="maya@northwind.io",
            name="Maya",
            scopes=("crm.objects.deals.read",),
            now=NOW,
        )
        context = _task_context(database)

        first = connect_first.instead_of_browsing(
            context, "https://app.hubspot.com/contacts/1/deals", is_url=True
        )
        second = connect_first.instead_of_browsing(
            context, "https://app.hubspot.com/contacts/1/deals", is_url=True
        )

    assert first is not None
    assert "HubSpot" in first
    assert "already connected" in first
    assert "GetDynamicTools" in first
    assert "CallDynamicTool" in first
    assert "try again" in first.lower()
    assert second is None


def test_instead_of_browsing_warns_for_unconnected_app_in_chat_and_background() -> None:
    with closing(connect()) as database:
        chat_ctx = _task_context(database, session_id="chat-1", source="chat", trigger="chat")
        bg_ctx = _task_context(database, session_id="job-1", source="job", trigger="job")

        chat_refusal = connect_first.instead_of_browsing(
            chat_ctx, "Open https://acme.lightning.force.com/deals", is_url=False
        )
        bg_refusal = connect_first.instead_of_browsing(
            bg_ctx, "https://acme.lightning.force.com/deals", is_url=True
        )

    assert chat_refusal is not None
    assert "Salesforce" in chat_refusal
    assert "AskToConnect" in chat_refusal
    assert "salesforce" in chat_refusal
    assert "try again" in chat_refusal.lower()

    assert bg_refusal is not None
    assert "Salesforce" in bg_refusal
    assert "stuck_fix connect" in bg_refusal
    assert "salesforce" in bg_refusal
    assert "try again" in bg_refusal.lower()


def test_instead_of_browsing_treats_needs_reconnect_as_unconnected() -> None:
    with closing(connect()) as database:
        saved = connections.save_connection(
            database,
            provider="hubspot",
            address="maya@northwind.io",
            name="Maya",
            scopes=("crm.objects.deals.read",),
            now=NOW,
        )
        connections.mark_needs_reconnect(database, saved, "token expired", now=NOW)
        context = _task_context(database)

        refusal = connect_first.instead_of_browsing(
            context, "https://app.hubspot.com/contacts/1/deals", is_url=True
        )

    assert refusal is not None
    assert "HubSpot" in refusal
    assert "AskToConnect" in refusal
    assert "already connected" not in refusal


def test_instead_of_browsing_shares_warning_across_task_family_and_falls_back_to_session() -> None:
    with closing(connect()) as database:
        parent_ctx = _task_context(
            database, session_id="chat-family", source="chat", trigger="chat"
        )
        assert parent_ctx.run_state.task is not None
        child_ctx = _task_context(
            database,
            session_id="chat-family",
            source="chat",
            trigger="job",
            parent_id=parent_ctx.run_state.task.id,
        )
        other_ctx = _task_context(database, session_id="chat-other", source="chat", trigger="chat")
        no_task_ctx = _task_context(database, session_id="no-task", with_task=False)

        assert (
            connect_first.instead_of_browsing(
                parent_ctx, "Check https://app.hubspot.com/deals", is_url=False
            )
            is not None
        )
        assert (
            connect_first.instead_of_browsing(
                child_ctx, "https://app.hubspot.com/deals", is_url=True
            )
            is None
        )
        assert (
            connect_first.instead_of_browsing(
                other_ctx, "https://app.hubspot.com/deals", is_url=True
            )
            is not None
        )
        assert (
            connect_first.instead_of_browsing(
                no_task_ctx, "https://app.hubspot.com/deals", is_url=True
            )
            is not None
        )
        assert (
            connect_first.instead_of_browsing(
                no_task_ctx, "https://app.hubspot.com/deals", is_url=True
            )
            is None
        )


def test_instead_of_browsing_ignores_non_app_and_unconnectable_sites() -> None:
    with closing(connect()) as database:
        context = _task_context(database)

        assert (
            connect_first.instead_of_browsing(
                context, "https://portal.acme-widgets.example/invoices", is_url=True
            )
            is None
        )
        assert (
            connect_first.instead_of_browsing(context, "https://github.com/acme/repo", is_url=True)
            is None
        )


def test_instead_of_browsing_caps_warned_set_and_resets_cleanly() -> None:
    with closing(connect()) as database:
        for i in range(520):
            ctx = _task_context(database, session_id=f"sess-{i}", with_task=False)
            assert (
                connect_first.instead_of_browsing(ctx, "https://app.hubspot.com/deals", is_url=True)
                is not None
            )

        assert len(connect_first._BROWSER_GUARD_WARNED) <= 512  # pyright: ignore[reportPrivateUsage] - verifies the in-memory guard cap directly
        connect_first.reset_browser_guard()
        assert len(connect_first._BROWSER_GUARD_WARNED) == 0  # pyright: ignore[reportPrivateUsage] - verifies reset_browser_guard empties the cache


def test_browser_navigate_blocks_first_app_site_call_and_allows_retry() -> None:
    name_cloud_computer()
    fake = FakeCloudComputer()
    url = "https://app.hubspot.com/contacts/1/deals"
    fake.page(url, title="HubSpot", snapshot="[1]<button />Deals")
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    with closing(connect()) as database:
        context = replace(
            _task_context(database),
            services=ServiceContext(cloud_computer=client, providers=_Connectable()),
        )

        first = json.loads(asyncio.run(browser_navigate({"url": url}, context)))
        assert "error" in first
        assert "HubSpot" in str(first["error"])
        assert "AskToConnect" in str(first["error"])
        assert fake.requests == []

        second = json.loads(asyncio.run(browser_navigate({"url": url}, context)))
        assert "error" not in second
        assert second["url"] == url
        assert [req.path for req in fake.requests if req.path == "/browser/navigate"] == [
            "/browser/navigate"
        ]


def test_browser_navigate_allows_non_app_site_immediately() -> None:
    name_cloud_computer()
    fake = FakeCloudComputer()
    url = "https://portal.acme-widgets.example/invoices"
    fake.page(url, title="Acme", snapshot="[1]<button />Invoices")
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    with closing(connect()) as database:
        context = replace(
            _task_context(database),
            services=ServiceContext(cloud_computer=client, providers=_Connectable()),
        )

        opened = json.loads(asyncio.run(browser_navigate({"url": url}, context)))
        assert "error" not in opened
        assert opened["url"] == url


def _run_task(args: JsonObject, context: ToolContext) -> dict[str, object]:
    decl = declared_now("Task")
    assert decl is not None

    async def _call() -> str:
        out = decl.handler(args, context)
        return await out if inspect.isawaitable(out) else out

    return json.loads(asyncio.run(_call()))


def test_task_computer_use_blocks_app_url_once_and_does_not_block_executor() -> None:
    name_cloud_computer()
    delegated: list[tuple[str, JsonObject]] = []

    async def fake_delegate(name: str, args: JsonObject, _context: ToolContext) -> str:
        delegated.append((name, args))
        return json.dumps({"subagent_id": "child-1", "status": "running"})

    with closing(connect()) as database:
        connections.save_connection(
            database,
            provider="hubspot",
            address="maya@northwind.io",
            name="Maya",
            scopes=("crm.objects.deals.read",),
            now=NOW,
        )
        context = replace(
            _task_context(database),
            decision=DecisionContext(delegate=fake_delegate),
        )
        cu_args: JsonObject = {
            "subagent_type": "computerUse",
            "description": "Check HubSpot deals",
            "prompt": "Open https://app.hubspot.com/contacts/1/deals and list open deals.",
        }
        exec_args: JsonObject = {
            "subagent_type": "executor",
            "description": "Check HubSpot deals",
            "prompt": "Read deals from https://app.hubspot.com/contacts/1/deals.",
        }

        first = _run_task(cu_args, context)
        assert "error" in first
        assert "HubSpot" in str(first["error"])
        assert "GetDynamicTools" in str(first["error"])
        assert delegated == []

        exec_result = _run_task(exec_args, context)
        assert "error" not in exec_result
        assert len(delegated) == 1

        second = _run_task(cu_args, context)
        assert "error" not in second
        assert len(delegated) == 2


def test_computer_use_retry_lets_child_browser_navigate_proceed_without_second_warning() -> None:
    name_cloud_computer()
    fake = FakeCloudComputer()
    url = "https://acme.lightning.force.com/lightning/o/Opportunity/list"
    fake.page(url, title="Salesforce", snapshot="[1]<button />Deals")
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)

    async def fake_delegate(name: str, args: JsonObject, _context: ToolContext) -> str:
        return json.dumps({"subagent_id": "child-1", "status": "running"})

    with closing(connect()) as database:
        parent_ctx = replace(
            _task_context(database, session_id="chat-e2e"),
            decision=DecisionContext(delegate=fake_delegate),
        )
        assert parent_ctx.run_state.task is not None
        child_ctx = replace(
            _task_context(
                database,
                session_id="chat-e2e",
                source="chat",
                trigger="job",
                parent_id=parent_ctx.run_state.task.id,
            ),
            services=ServiceContext(cloud_computer=client, providers=_Connectable()),
        )
        cu_args: JsonObject = {
            "subagent_type": "computerUse",
            "description": "Check Salesforce",
            "prompt": f"Open {url} and check the pipeline.",
        }

        first = _run_task(cu_args, parent_ctx)
        assert "error" in first
        second = _run_task(cu_args, parent_ctx)
        assert "error" not in second

        opened = json.loads(asyncio.run(browser_navigate({"url": url}, child_ctx)))
        assert "error" not in opened
        assert opened["url"] == url
