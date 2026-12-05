"""The capability line: what a run can do, from its tools alone (the prompt's snapshot) or from its
tools and live connection state (each request's task note)."""

import re
from collections.abc import AsyncIterator, Iterator
from contextlib import closing
from dataclasses import dataclass
from sqlite3 import Connection
from typing import cast

import pytest

from atlas import files_computer
from atlas.devices.devices import Devices, Line
from atlas.integrations.providers import Providers
from atlas.memory.store import MemoryStore
from atlas.store.connections import mark_needs_reconnect, save_connection
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, capability_line
from atlas.tools.toolsets import BROWSER_ASK_USER, tools_in
from tests.api.cloud_computers import name_cloud_computer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_mcp_vendor import FakeMcpVendor

CHAT = frozenset(tools_in("chat"))
_SECTIONS = re.compile(r"(Available now|When connected|Not connected|Needs reconnecting): ")


def _parts(line: str) -> dict[str, list[str]]:
    """Each section of the line and its entries, without the closing note or full stops."""
    pieces = _SECTIONS.split(line)
    parts: dict[str, list[str]] = {}
    for title, body in zip(pieces[1::2], pieces[2::2], strict=True):
        body = re.split(r"\. (?:Each request|Other apps)", body)[0].strip().removesuffix(".")
        parts[title] = [entry.strip() for entry in re.split(r" · |, (?![^(]*\))", body)]
    return parts


@pytest.fixture(autouse=True)
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    name_cloud_computer()
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")


@pytest.fixture
def database() -> Iterator[Connection]:
    with closing(connect()) as database:
        yield database


@dataclass
class _Line:
    """A Mac's line that nothing in these tests asks."""


@pytest.fixture
async def providers(
    fake_google: FakeGoogle, fake_hubspot: FakeHubSpot, fake_crm_apps: dict[str, FakeMcpVendor]
) -> AsyncIterator[Providers]:
    providers = Providers(
        fake_google.provider(), fake_hubspot.provider(), fake_crm_apps["attio"].provider()
    )
    yield providers
    await providers.aclose()


def _context(
    database: Connection, providers: Providers, devices: Devices | None = None
) -> ToolContext:
    return ToolContext(
        "capabilities",
        MemoryStore(),
        database,
        providers=providers,
        devices=devices or Devices(database),
        cloud_computer=object(),
    )


def test_without_a_run_the_line_names_kinds_of_work_and_what_needs_a_connection() -> None:
    parts = _parts(capability_line(CHAT))

    available, connected = parts["Available now"], parts["When connected"]
    assert {"web research", "shell commands", "document creation"} <= set(available)
    # Chat only looks at the browser, and drives it through a computerUse Subagent.
    assert "cloud browser (through a computerUse Subagent)" in available
    assert {
        "email",
        "calendar",
        "CRM",
        "Slack",
        "Notion",
        "Mac files",
        "any app's data on a Mac",
        "Notes",
        "Messages",
    } <= set(connected)
    assert not {"email", "Slack", "Notes"} & set(available)
    assert "Not connected" not in parts


def test_where_no_mac_app_runs_commands_the_line_never_offers_a_macs_app_data() -> None:
    # Shell takes no Mac's machineId there (`files_computer.commands_on_a_mac`), so connecting a
    # Mac later in the run would reach nothing through it.
    files_computer.engine_reads_on("linux")

    parts = _parts(capability_line(CHAT))

    assert "any app's data on a Mac" not in {e for entries in parts.values() for e in entries}
    assert "commands that change the user's computer" in parts["When connected"]


def test_a_kind_of_work_shows_only_when_its_tools_are_in_the_run() -> None:
    assert _parts(capability_line({"WebSearch", "memory"})) == {"Available now": ["web research"]}
    assert "cloud browser" not in capability_line({BROWSER_ASK_USER, "OpenUrl"})
    assert _parts(capability_line({"OpenUrl", "ClickElement"})) == {
        "Available now": ["cloud browser"]
    }
    assert capability_line({"memory"}) == ""


@pytest.mark.anyio
async def test_with_nothing_connected_the_tool_backed_apps_are_not_connected(
    database: Connection, providers: Providers
) -> None:
    parts = _parts(capability_line(CHAT, _context(database, providers)))

    assert {"web research", "shell commands", "document reading"} <= set(parts["Available now"])
    assert {
        "email (Google can be connected)",
        "calendar (Google can be connected)",
        "Slack",
        "Notion",
        "Linear",
    } <= set(parts["Not connected"])
    assert "CRM (HubSpot or Pipedrive can be connected)" in parts["Not connected"]
    assert "When connected" not in parts
    # Apps reached only through the apps' pair, and the Mac's, are named only when they serve.
    everything = {entry for entries in parts.values() for entry in entries}
    assert not {"Attio", "Mac files", "Notes", "LinkedIn research"} & everything


@pytest.mark.anyio
async def test_a_chat_request_hears_that_other_apps_on_the_connectors_page_can_be_connected(
    database: Connection, providers: Providers
) -> None:
    other_apps = "Other apps on the Connectors page can be connected too; AskToConnect says which."

    assert capability_line(CHAT, _context(database, providers)).endswith(other_apps)
    assert other_apps not in capability_line(CHAT - {"AskToConnect"}, _context(database, providers))
    # The prompt's snapshot says nothing about what is connected now.
    assert other_apps not in capability_line(CHAT)


@pytest.mark.anyio
async def test_connected_accounts_name_their_products(
    database: Connection, providers: Providers
) -> None:
    save_connection(database, provider="google", address="maya@acme.com", name="", scopes=(), now=0)
    save_connection(database, provider="attio", address="maya@acme.com", name="", scopes=(), now=0)

    parts = _parts(capability_line(CHAT, _context(database, providers)))

    available = parts["Available now"]
    assert {"email (Gmail)", "calendar (Google Calendar)", "Attio"} <= set(available)
    assert not {"email", "calendar"} & set(parts["Not connected"])
    assert "CRM (HubSpot or Pipedrive can be connected)" in parts["Not connected"]


@pytest.mark.anyio
async def test_the_line_never_says_run_a_word_the_user_never_sees(
    database: Connection, providers: Providers
) -> None:
    # Live 2026-11-03 Atlas told the user "email isn't connected in this run".
    live = capability_line(CHAT, _context(database, providers))

    assert "Not connected" in live
    for line in (capability_line(CHAT), live):
        assert not re.search(r"\brun\b", line)


@pytest.mark.anyio
async def test_a_crm_is_named_by_its_connection_and_a_broken_one_needs_reconnecting(
    database: Connection, providers: Providers
) -> None:
    hubspot = save_connection(
        database, provider="hubspot", address="maya@acme.com", name="", scopes=(), now=0
    )
    assert (
        "CRM (HubSpot)"
        in _parts(capability_line(CHAT, _context(database, providers)))["Available now"]
    )

    mark_needs_reconnect(database, hubspot, "The token was revoked.")

    parts = _parts(capability_line(CHAT, _context(database, providers)))
    assert parts["Needs reconnecting"] == ["CRM (HubSpot)"]
    assert "CRM (HubSpot)" not in parts["Available now"]
    # The apps' pair reaches HubSpot too; it is named once, as the CRM.
    assert "HubSpot" not in {entry for entries in parts.values() for entry in entries}


@pytest.mark.anyio
async def test_mac_labels_follow_what_a_switched_on_mac_allows(
    database: Connection, providers: Providers
) -> None:
    devices = Devices(database)
    devices.attach(
        "mac-1",
        name="Maya's MacBook",
        platform="macos",
        connectors=["apple_notes"],
        line=cast(Line, _Line()),
    )

    available = _parts(capability_line(CHAT, _context(database, providers, devices)))[
        "Available now"
    ]

    assert "Notes" in available
    assert not {"Messages", "Mac files"} & set(available)


@pytest.mark.anyio
async def test_a_windows_pc_with_commands_on_changes_the_computer_but_reads_no_apps_data(
    database: Connection, providers: Providers
) -> None:
    # Commands on a Windows PC runs only commands that change it, in PowerShell; reading any
    # app's data in a sealed box is a Mac's alone (live 2026-12-04, run
    # 2026-12-04-12-30-32-2995283).
    devices = Devices(database)
    devices.attach(
        "pc-1",
        name="Maya's PC",
        platform="windows",
        connectors=["mac_commands"],
        line=cast(Line, _Line()),
    )

    parts = _parts(capability_line(CHAT, _context(database, providers, devices)))

    assert "commands that change the user's computer" in parts["Available now"]
    assert "any app's data on a Mac" not in {e for entries in parts.values() for e in entries}


@pytest.mark.anyio
async def test_a_mac_with_commands_on_reads_any_apps_data_and_changes_the_computer(
    database: Connection, providers: Providers
) -> None:
    devices = Devices(database)
    devices.attach(
        "mac-1",
        name="Maya's MacBook",
        platform="macos",
        connectors=["mac_commands"],
        line=cast(Line, _Line()),
    )

    available = _parts(capability_line(CHAT, _context(database, providers, devices)))[
        "Available now"
    ]

    assert {"any app's data on a Mac", "commands that change the user's computer"} <= set(available)


@pytest.mark.anyio
async def test_cloud_tools_need_the_run_to_have_its_cloud_computer(
    database: Connection, providers: Providers
) -> None:
    context = ToolContext("capabilities", MemoryStore(), database, providers=providers)

    available = _parts(capability_line(CHAT, context))["Available now"]

    assert not {
        "cloud browser",
        "cloud browser (through a computerUse Subagent)",
        "cloud desktop",
        "shell commands",
    } & set(available)
    assert "web research" in available


@pytest.mark.anyio
async def test_a_missing_crm_names_only_pipedrive_where_no_crm_can_be_signed_in_to(
    database: Connection, fake_google: FakeGoogle
) -> None:
    # Live 2026-10-20 Atlas asked "Which CRM should I connect?" offering HubSpot, Salesforce and
    # Pipedrive where none could be connected, and learned so only once the rep picked one.
    # Pipedrive's pasted key connects it on any Atlas.
    providers = Providers(fake_google.provider())
    try:
        parts = _parts(capability_line(CHAT, _context(database, providers)))
    finally:
        await providers.aclose()

    assert "CRM (Pipedrive can be connected)" in parts["Not connected"]


@pytest.mark.anyio
async def test_a_missing_mailbox_and_calendar_say_which_apps_can_connect_them(
    database: Connection, fake_google: FakeGoogle
) -> None:
    # Live 2026-11-07 (trace 32808e15) "Not connected: email, calendar, CRM (none can be
    # connected yet)" was read as email couldn't be connected either, where Google could.
    providers = Providers(fake_google.provider())
    try:
        parts = _parts(capability_line(CHAT, _context(database, providers)))
    finally:
        await providers.aclose()

    assert {
        "email (Google can be connected)",
        "calendar (Google can be connected)",
        "CRM (Pipedrive can be connected)",
    } <= set(parts["Not connected"])
