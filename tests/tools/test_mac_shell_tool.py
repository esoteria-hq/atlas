"""A command for the user's computer that must be asked about never runs where no card can ask."""

import asyncio
import json
from contextlib import closing

from atlas.devices.devices import Devices
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.mac_shell import run_computer_command
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_context import RunContext, ServiceContext


class _Line:
    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        raise AssertionError(f"the Mac was asked {method}")


def test_asking_every_time_with_no_card_to_ask_on_refuses() -> None:
    with closing(connect()) as database:
        devices = Devices(database)
        devices.attach(
            "mac-1",
            name="Maya's MacBook",
            platform="macos",
            connectors=["mac_commands"],
            line=_Line(),
        )
        context = ToolContext(
            "s1",
            MemoryStore(),
            database,
            services=ServiceContext(devices=devices),
            run_state=RunContext(tool_call_id="c1"),
        )
        said = json.loads(asyncio.run(run_computer_command({"command": "npm install"}, context)))

    assert "asks before each command" in said["error"]
