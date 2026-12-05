"""Discovery says a tool is not_connected when nothing the rep connected can serve it, so the model
tells the rep what to connect instead of calling it to find out."""

import json
import re
import subprocess
import sys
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
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import JsonObject, ToolContext, definitions, namespace_of
from atlas.tools.toolsets import TOOLSETS

# Reaching an account or a Mac: a tool whose module does this needs something connected.
_REACHES = re.compile(
    r"\b(selected_connection|reach_from|reachable_from|reach_for|reachable|ask_mac)\(|"
    r"devices\.ask\("
)
# Tools in those modules that work with nothing connected: what they read or change is Atlas's own.
_NEED_NOTHING = {
    "WriteDocument",  # a document Atlas writes; mail or Drive is reached only for a source
    "CheckDocument",  # a document Atlas published
    "UpdateCampaign",  # the campaign plans Atlas keeps; a sender or CRM is chosen, not reached
    "ReadProspectList",  # the prospect lists Atlas kept
    "EditProspectList",  # keeps rows on those lists, Apollo's or Clay's research alike
    "ProposeSalesQuote",  # Atlas's own work; a campaign's sending mailbox is checked, not reached
    # Its `from` copies a file the user sent or Atlas made, which needs no Mac connected.
    "CopyToCloudComputer",
    "GetDynamicTools",  # discovery itself, which reads connections to say what's connected
    "CallDynamicTool",
}
# Every registration as it happens, in a fresh interpreter: the tool, the module that registered
# it (a loop's helper included), and whether it said what it needs.
_RECORD = """
import importlib.machinery, json, sys
seen = {}

def recording(real):
    def register(name, *args, needs=None, **kwargs):
        seen[name] = [sys._getframe(1).f_globals["__name__"], needs is not None]
        real(name, *args, needs=needs, **kwargs)
    return register

class Registry(importlib.machinery.PathFinder):
    # Wraps register as the registry finishes loading, before any tool module imports it.
    @classmethod
    def find_spec(cls, name, path=None, target=None):
        if name != "atlas.tools.registry":
            return None
        spec = super().find_spec(name, path, target)
        run = spec.loader.exec_module
        def exec_module(module):
            run(module)
            module.register = recording(module.register)
        spec.loader.exec_module = exec_module
        return spec

sys.meta_path.insert(0, Registry)
import atlas.api.app
print(json.dumps(seen))
"""


def _registrations() -> dict[str, tuple[str, bool]]:
    done = subprocess.run(
        [sys.executable, "-c", _RECORD], capture_output=True, text=True, check=True
    )
    return {
        name: (module, declared) for name, (module, declared) in json.loads(done.stdout).items()
    }


def _catalog() -> list[JsonObject]:
    seen: dict[str, JsonObject] = {}
    for toolset in TOOLSETS:
        for tool in definitions(toolset):
            seen.setdefault(tool["name"], tool)
    return list(seen.values())


@pytest.fixture
def nothing_connected() -> Iterator[ToolContext]:
    catalog = _catalog()
    with closing(connect()) as database:
        yield ToolContext(
            "discovery",
            MemoryStore(),
            database,
            devices=Devices(database),
            tool_catalog=catalog,
            offered=frozenset(tool["name"] for tool in catalog),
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


class _Line:
    """A Device's line that nothing in these tests asks."""


# What a Mac's Atlas alone does: open or change a file (`OnTheMac("mac_files", macs_only=True)`).
@pytest.mark.parametrize("name", ["OpenMacFile", "EditMacFiles", "CopyFromCloudComputer"])
def test_a_mac_only_tool_with_only_the_engines_own_device_on_the_line_is_not_connected(
    name: str, nothing_connected: ToolContext
) -> None:
    # A Self-hosted Linux engine beside a Mac that sleeps: its own Device reads files, but opens
    # or changes none.
    files_computer.engine_reads_on("linux", beside_a_mac=True)
    devices = cast(Devices, nothing_connected.devices)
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


@pytest.mark.parametrize("name", ["OpenMacFile", "EditMacFiles", "CopyFromCloudComputer"])
def test_a_mac_only_tool_with_a_mac_on_the_line_is_served_by_that_mac(
    name: str, nothing_connected: ToolContext
) -> None:
    devices = cast(Devices, nothing_connected.devices)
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
        f"atlas.tools.{module.stem}"
        for module in Path(atlas.tools.__file__).parent.glob("*.py")
        if _REACHES.search(module.read_text())
    }
    registered = _registrations()
    checked = [name for name, (module, _) in registered.items() if module in reaching]
    undeclared = sorted(
        f"{name} ({registered[name][0]})"
        for name in checked
        if not registered[name][1] and name not in _NEED_NOTHING
    )
    assert len(checked) > 60
    assert undeclared == [], (
        f"{undeclared} reach an account or a Mac but declare no needs=: register each with "
        "needs=Account(<kind>) or needs=OnTheMac(...), with its row= on the Connectors page for an "
        "Account, or add it to _NEED_NOTHING here with why."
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
    # "Search my files" weighed SearchFiles off the catalog's cut descriptions, which never said it
    # searches Atlas's own files, not the user's Mac (verify-atlas run 2026-12-04-14-13-06-55623).
    # Off a Mac the warning names the user's computer, and survives the cut too.
    files_computer.engine_reads_on(platform)
    listed = json.loads(get_dynamic_tools({}, replace(nothing_connected, tool_catalog=_catalog())))
    short = {
        tool["name"]: tool["description"]
        for namespace in listed["namespaces"]
        for tool in namespace["tools"]
    }
    assert f"Not for the user's {computer} (SearchComputerFiles)" in short["SearchFiles"]
