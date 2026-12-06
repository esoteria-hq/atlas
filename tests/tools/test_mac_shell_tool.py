"""A command for the user's computer that must be asked about never runs where no card can ask: a
run with no way to show one is refused (.scratch/mac-run-and-change/issues/03)."""

import asyncio
import json
from contextlib import closing
from dataclasses import dataclass

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.mac_shell import run_computer_command
from atlas.tools.registry import ToolContext


@dataclass
class _OnTheLine:
    device_id: str
    platform: str = "macos"


class _Line:
    """A device line with one computer, Commands on, that must never be asked."""

    def switched_on(self, connector: str) -> list[_OnTheLine]:
        return [_OnTheLine("mac-1")]


def test_asking_every_time_with_no_card_to_ask_on_refuses() -> None:
    with closing(connect()) as database:
        context = ToolContext("s1", MemoryStore(), database, tool_call_id="c1", devices=_Line())
        said = json.loads(asyncio.run(run_computer_command({"command": "npm install"}, context)))

    assert "asks before each command" in said["error"]
