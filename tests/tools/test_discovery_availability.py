"""Discovery says a tool is not_connected when nothing the user connected can serve it."""

import json
import re
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

import atlas.tools
from atlas import files_computer
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices, Line
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools import declarations
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import JsonObject, ToolContext, definitions, namespace_of
from atlas.tools.tool_context import CatalogContext, ServiceContext
from atlas.tools.toolsets import TOOLSETS

_REACHES = re.compile(
    r"\b(selected_connection|reach_from|reachable_from|reach_for|reachable|ask_mac)\(|"
    r"devices\.ask\("
)


def _catalog() -> list[JsonObject]:
    seen: dict[str, JsonObject] = {}
    for toolset in TOOLSETS:
        for tool in definitions(toolset):
            seen.setdefault(tool["name"], tool)
    return list(seen.values())


@pytest.fixture
def devices() -> Iterator[Devices]:
    with closing(connect()) as database:
        yield Devices(database)


@pytest.fixture
def nothing_connected(devices: Devices) -> ToolContext:
    catalog = _catalog()
    return ToolContext(
        "discovery",
        MemoryStore(),
        devices.database,
        services=ServiceContext(devices=devices),
        catalog=CatalogContext(
            tool_catalog=catalog, offered=frozenset(tool["name"] for tool in catalog)
        ),
    )


def _availability(name: str, context: ToolContext) -> JsonObject:
    described = json.loads(
        get_dynamic_tools({"namespace": namespace_of(name), "toolName": name}, context)
    )
    assert "availability" in described, described
    return described["availability"]


@pytest.mark.parametrize(
    "name",
    [
        "SearchX",
        "SearchXquik",
        "SearchYouTube",
        "ReadYouTubeTranscript",
        "SearchTikTok",
        "ReadLinkedInProfile",
        "SearchReddit",
        "ListGitHubRepositories",
        "FindApolloProspects",
        "RunClayResearch",
        "EditCrmRecord",
        "SearchEmailThreads",
        "SendSlackMessage",
    ],
)
def test_a_tool_whose_account_isnt_connected_is_not_connected(
    name: str, nothing_connected: ToolContext
) -> None:
    availability = _availability(name, nothing_connected)
    assert availability["category"] == "not_connected"
    assert availability["connections"] == []


@pytest.mark.parametrize(
    "name", ["MacReadNotes", "SearchIMessages", "SearchComputerFiles", "SearchObsidian"]
)
def test_a_mac_tool_with_no_mac_on_the_line_is_not_connected(
    name: str, nothing_connected: ToolContext
) -> None:
    availability = _availability(name, nothing_connected)
    assert availability["category"] == "not_connected"
    assert availability["macs"] == []


class _Line: ...


@pytest.mark.parametrize("name", ["OpenComputerFile", "CopyFromCloudComputer"])
def test_a_mac_only_tool_with_only_the_engines_own_device_on_the_line_is_not_connected(
    name: str, nothing_connected: ToolContext, devices: Devices
) -> None:
    files_computer.engine_reads_on("linux", beside_a_mac=True)
    devices.attach(
        ENGINE_DEVICE_ID,
        name="framework",
        platform="linux",
        connectors=["mac_files"],
        line=cast(Line, _Line()),
    )

    availability = _availability(name, nothing_connected)

    assert availability["category"] == "not_connected"
    assert availability["macs"] == []


def test_edit_computer_files_is_served_by_the_engines_own_device(
    nothing_connected: ToolContext, devices: Devices
) -> None:
    files_computer.engine_reads_on("linux")
    devices.attach(
        ENGINE_DEVICE_ID,
        name="framework",
        platform="linux",
        connectors=["mac_files"],
        line=cast(Line, _Line()),
    )

    availability = _availability("EditComputerFiles", nothing_connected)

    assert "category" not in availability
    assert availability["computers"] == ["framework"]


@pytest.mark.parametrize("name", ["OpenComputerFile", "EditComputerFiles", "CopyFromCloudComputer"])
def test_a_mac_only_tool_with_a_mac_on_the_line_is_served_by_that_mac(
    name: str, nothing_connected: ToolContext, devices: Devices
) -> None:
    devices.attach(
        "mac-1",
        name="Maya's MacBook",
        platform="macos",
        connectors=["mac_files", "mac_commands"],
        line=cast(Line, _Line()),
    )

    availability = _availability(name, nothing_connected)

    assert "category" not in availability
    assert availability["macs"] == ["Maya's MacBook"]


def test_a_namespace_marks_each_unconnected_tool(nothing_connected: ToolContext) -> None:
    found = json.loads(get_dynamic_tools({"namespace": "research"}, nothing_connected))
    youtube = next(tool for tool in found["tools"] if tool["name"] == "SearchYouTube")
    assert youtube["availability"]["category"] == "not_connected"


def test_a_tool_that_needs_nothing_connected_has_no_connection_hint(
    nothing_connected: ToolContext,
) -> None:
    availability = _availability("memory", nothing_connected)
    assert "category" not in availability
    assert "connections" not in availability


def test_every_tool_that_reaches_an_account_or_a_mac_says_what_it_needs() -> None:
    reaching = {
        f"atlas/tools/{module.name}"
        for module in Path(atlas.tools.__file__).parent.glob("*.py")
        if _REACHES.search(module.read_text())
    }
    registered = {
        name: declarations.registered_in(name) for name in declarations.registered_names()
    }
    checked = [name for name, path in registered.items() if path in reaching]
    undeclared = sorted(
        f"{name} ({registered[name]})"
        for name in checked
        if (tool := declarations.declared_now(name)) is not None
        and tool.connector.needs is declarations.Undeclared.NEEDS
    )
    assert len(checked) > 60
    assert undeclared == [], (
        f"{undeclared} reach an account or a Mac but declare no needs=: register each with "
        "needs=Account(<kind>) or needs=OnTheMac(...), with its row= on the Connectors page for an "
        "Account, or needs=None for a tool that works with nothing connected."
    )


def test_a_tool_that_keeps_atlas_own_rows_needs_nothing_connected(
    nothing_connected: ToolContext,
) -> None:
    availability = _availability("EditProspectList", nothing_connected)
    assert "category" not in availability
    assert "connections" not in availability


@pytest.mark.parametrize(
    ("platform", "computer"), [(None, "Mac"), ("windows", "PC"), ("linux", "computer")]
)
def test_the_catalog_says_which_files_each_search_reaches_before_its_cut(
    nothing_connected: ToolContext, platform: str | None, computer: str
) -> None:
    files_computer.engine_reads_on(platform)
    listed = json.loads(
        get_dynamic_tools(
            {},
            replace(
                nothing_connected,
                catalog=replace(nothing_connected.catalog, tool_catalog=_catalog()),
            ),
        )
    )
    short = {
        tool["name"]: tool["description"]
        for namespace in listed["namespaces"]
        for tool in namespace["tools"]
    }
    assert f"Not for the user's {computer} (SearchComputerFiles)" in short["SearchFiles"]
