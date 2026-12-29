"""On a Self-hosted Atlas off a Mac with no Mac app, nothing the model reads says the user's
computer is a Mac."""

import json
import re
import sqlite3
from contextlib import closing

import pytest

from atlas import files_computer
from atlas.devices.devices import ENGINE_DEVICE_ID, Devices
from atlas.harness.prompt import Surface, Trigger
from atlas.memory.store import MemoryStore
from atlas.store import devices
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog, frozen_tools
from atlas.tools.capabilities import capability_line
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import OnTheMac, ToolContext, definitions, needs_of
from atlas.tools.tool_context import CatalogContext, ServiceContext
from atlas.tools.toolsets import TOOLSETS, tools_in
from tests.api.own_coding_agents import switch_on
from tests.harness.run_kinds import prompt_of

A_MAC_OF_THEIRS = re.compile(
    r".{0,60}(?:(?<!\b[Aa] )\bMac(?:s|'s)?\b|\w*[a-z]Mac[A-Z]\w*|\bMac[A-Z]\w*|id=\"mac\""
    r"|\"namespace\": \"mac\"|Spotlight|iCloud|macOS).{0,40}"
)
SURFACES: dict[str, tuple[Trigger, str, Surface | None]] = {
    "chat": ("chat", "chat", None),
    "compose": ("compose", "compose", None),
    "routine": ("job", "routine", None),
    "wake-up": ("event", "proactive", None),
    "brief": ("event", "brief", None),
    "rolodex reading": ("job", "rolodex_reading", "rolodex"),
    "coordinator": ("job", "coordinator", "coordinator"),
}


def _engine_device(database: sqlite3.Connection) -> None:
    devices.seen(
        database,
        ENGINE_DEVICE_ID,
        name="framework",
        platform="linux",
        connectors=["mac_files"],
        now=0,
    )


def _said(text: str) -> list[str]:
    return [hit.group(0) for hit in A_MAC_OF_THEIRS.finditer(text)]


@pytest.mark.parametrize("surface", list(SURFACES))
def test_off_a_mac_no_prompt_or_tool_says_the_users_computer_is_a_mac(surface: str) -> None:
    files_computer.engine_reads_on("linux")
    trigger, toolset, shown = SURFACES[surface]
    with closing(connect()) as database:
        _engine_device(database)
        prompt, _ = prompt_of(database, "no-mac", trigger=trigger, toolset=toolset, surface=shown)
        session = database.execute("SELECT id FROM sessions").fetchone()[0]
        tools = frozen_tools(database, session)

    said = {"prompt": _said(prompt)} | {tool["name"]: _said(json.dumps(tool)) for tool in tools}

    assert {where: hits for where, hits in said.items() if hits} == {}


def test_off_a_mac_each_namespace_the_chat_lists_says_no_mac() -> None:
    files_computer.engine_reads_on("linux")
    with closing(connect()) as database:
        _engine_device(database)
        prompt, _ = prompt_of(database, "no-mac", trigger="chat", toolset="chat")
        session = database.execute("SELECT id FROM sessions").fetchone()[0]
        catalog = frozen_tool_catalog(database, session)
        context = ToolContext(
            "no-mac",
            MemoryStore(),
            database,
            services=ServiceContext(devices=Devices(database)),
            catalog=CatalogContext(
                tool_catalog=catalog, offered=frozenset(tool["name"] for tool in catalog)
            ),
        )
        listed = {
            namespace: get_dynamic_tools({"namespace": namespace}, context)
            for namespace in re.findall(r'<namespace id="([\w-]+)"', prompt)
        }

    assert "atlas" in listed
    assert {namespace: _said(text) for namespace, text in listed.items() if _said(text)} == {}


class _OwnFiles:
    async def ask(self, method: str, params: dict[str, object]) -> dict[str, object]:
        return {}


def test_off_a_mac_the_capability_line_each_turn_says_no_mac() -> None:
    files_computer.engine_reads_on("linux")
    with closing(connect()) as database:
        devices_on_the_line = Devices(database)
        devices_on_the_line.attach(
            ENGINE_DEVICE_ID,
            name="framework",
            platform="linux",
            connectors=["mac_files"],
            line=_OwnFiles(),
        )
        context = ToolContext(
            "no-mac", MemoryStore(), database, services=ServiceContext(devices=devices_on_the_line)
        )
        hits = {
            toolset: found
            for toolset in sorted(TOOLSETS)
            if (
                found := [
                    hit
                    for line in (
                        capability_line(tools_in(toolset)),
                        capability_line(tools_in(toolset), context),
                    )
                    for hit in _said(line)
                ]
            )
        }

    assert hits == {}


def _reaches_off_a_mac(name: str) -> bool:
    needs = needs_of(name)
    return not isinstance(needs, OnTheMac) or (
        needs.connector == "mac_files" and not needs.macs_only
    )


def test_off_a_mac_no_tool_a_run_can_reach_says_the_users_computer_is_a_mac() -> None:
    files_computer.engine_reads_on("linux")
    seen: dict[str, list[str]] = {}
    for toolset in sorted(TOOLSETS):
        for users_own in (True, False):
            for tool in definitions(toolset, users_own=users_own):
                if (
                    _reaches_off_a_mac(tool["name"])
                    and tool["name"] not in seen
                    and (hits := _said(json.dumps(tool)))
                ):
                    seen[tool["name"]] = hits

    assert seen == {}


@pytest.mark.parametrize(("platform", "computer"), [(None, "Mac"), ("linux", "computer")])
def test_the_coding_job_and_contacts_cues_name_the_users_computer(
    platform: str | None, computer: str
) -> None:
    files_computer.engine_reads_on(platform)
    coding = next(tool for tool in definitions("chat") if tool["name"] == "CodingAgent")
    with closing(connect()) as database:
        prompt, _ = prompt_of(database, "cues", trigger="chat", toolset="chat")

    assert f'("do it on my {computer}":' in coding["description"]
    assert f"unless the user names the {computer}, its Contacts app or" in prompt


@pytest.mark.parametrize(
    ("platform", "beside_a_mac", "computer"),
    [("windows", False, "PC"), ("linux", True, "Mac")],
    ids=[
        "a Windows engine with no app that takes coding jobs",
        "a Mac's Files beside a Linux engine",
    ],
)
def test_with_no_linux_app_taking_coding_jobs_the_cue_keeps_the_users_own_word(
    platform: str, beside_a_mac: bool, computer: str
) -> None:
    # Only a Linux app with Commands on takes a coding job on Linux: a Linux engine alone is no
    # place for one, so a Mac user whose Atlas runs on a Linux server keeps their "Mac", and a PC
    # user the "PC" the cue said before Linux apps took coding jobs.
    files_computer.engine_reads_on(platform, beside_a_mac=beside_a_mac)
    coding = next(tool for tool in definitions("chat") if tool["name"] == "CodingAgent")

    assert f'("do it on my {computer}":' in coding["description"]
    assert files_computer.coding_computer() == "Mac"


# Any Mac said: where a Linux app takes coding jobs, even "a Mac" misplaces where one runs.
ANY_MAC = re.compile(r".{0,60}\bMacs?\b.{0,40}")


@pytest.mark.parametrize("engine", [None, "linux"], ids=["on the server", "self-hosted on Linux"])
@pytest.mark.parametrize(("trigger", "toolset"), [("chat", "chat"), ("job", "routine")])
def test_beside_a_linux_app_nothing_of_coding_jobs_says_a_mac(
    engine: str | None, trigger: Trigger, toolset: str
) -> None:
    files_computer.engine_reads_on(engine, beside_a_mac=False, linux_commands=True)
    switch_on()
    coding = next(tool for tool in definitions(toolset) if tool["name"] == "CodingAgent")
    with closing(connect()) as database:
        prompt, _ = prompt_of(database, "linux-app", trigger=trigger, toolset=toolset)
    code_changes = prompt.split("## Code changes", 1)[1].split("\n#", 1)[0]

    said = {
        "CodingAgent": ANY_MAC.findall(json.dumps(coding)),
        "Code changes": ANY_MAC.findall(code_changes),
    }

    assert {where: hits for where, hits in said.items() if hits} == {}
    assert '("do it on my computer":' in coding["description"]


def test_beside_a_linux_app_with_apps_on_chat_prompt_and_tools_say_no_mac() -> None:
    files_computer.set_computers(
        files_computer.FilesComputers(engine="linux", mac=False, commands=False, linux_app=True)
    )
    with closing(connect()) as database:
        _engine_device(database)
        devices.seen(
            database,
            "linux-1",
            name="framework",
            platform="linux",
            connectors=["mac_apps"],
            now=0,
        )
        prompt, _ = prompt_of(database, "linux-apps", trigger="chat", toolset="chat")
        session = database.execute("SELECT id FROM sessions").fetchone()[0]
        tools = frozen_tools(database, session)

    said = {"prompt": _said(prompt)} | {tool["name"]: _said(json.dumps(tool)) for tool in tools}
    assert {where: hits for where, hits in said.items() if hits} == {}


def test_off_a_mac_whole_disk_descriptions_have_no_mac_words() -> None:
    from atlas import paths

    files_computer.engine_reads_on("linux")
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("files:\n  whole_disk: true\n")

    tools = {tool["name"]: tool for tool in definitions("chat")}
    search_desc = tools["SearchComputerFiles"]["description"]
    list_desc = tools["ListComputerFolder"]["description"]

    assert "anywhere on the user's computer" in search_desc
    assert "anywhere on the user's computer" in list_desc
    assert _said(json.dumps(tools["SearchComputerFiles"])) == []
    assert _said(json.dumps(tools["ListComputerFolder"])) == []
