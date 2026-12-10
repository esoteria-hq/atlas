"""An Apps call waits as long as the desktop may take to answer it: a Windows PC's helper starting
for the first time took 3.8-26 s (Defender checking the new program, then it unpacks itself),
and the desktop gives a request sent before the helper first answers a minute. A call the
desktop never answers still fails, soon after that minute. Time here is the event loop's own,
moved on whenever nothing is ready, so the waits take no real time."""

import asyncio
import json
import selectors
from collections.abc import Awaitable
from contextlib import closing
from typing import Any

import pytest

from atlas.devices.devices import Devices, JsonObject
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.declarations import declared_now
from atlas.tools.tool_context import ServiceContext, ToolContext
from atlas.tools.toolsets import USERS_APPS

# The desktop's own longest wait for an Apps call: a helper that hasn't answered yet
# (desktop/src/main/helper/client.ts).
DESKTOP_LONGEST_S = 60
# The longest first start of a Windows PC's helper.
FIRST_START_S = 26
CALCULATOR = {"name": "Calculator", "pid": 7120, "bundle_id": "CalculatorApp.exe", "front": True}


class _SkipsWaits(selectors.BaseSelector):
    """A selector that, with nothing ready, moves `now` on by the time it was asked to wait."""

    def __init__(self) -> None:
        self.inner = selectors.DefaultSelector()
        self.now = 0.0

    def register(self, fileobj: Any, events: int, data: Any = None) -> selectors.SelectorKey:
        return self.inner.register(fileobj, events, data)

    def unregister(self, fileobj: Any) -> selectors.SelectorKey:
        return self.inner.unregister(fileobj)

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        ready = self.inner.select(0)
        if not ready and timeout:
            self.now += timeout
        return ready

    def get_map(self) -> Any:
        return self.inner.get_map()

    def close(self) -> None:
        self.inner.close()


class _VirtualTime(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        self.clock = _SkipsWaits()
        super().__init__(self.clock)

    def time(self) -> float:
        return self.clock.now


def _run[T](work: Awaitable[T]) -> tuple[T, float]:
    """`work`'s result, and how long it took on the loop's clock."""
    loop = _VirtualTime()
    try:
        return loop.run_until_complete(work), loop.time()
    finally:
        loop.close()


class _StartingPc:
    """A PC whose desktop answers `apps.list` after `after_s` seconds, or never."""

    def __init__(self, after_s: float | None) -> None:
        self.after_s = after_s

    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        assert method == "apps.list"
        if self.after_s is None:
            await asyncio.Event().wait()
        await asyncio.sleep(self.after_s or 0)
        return {"apps": [CALCULATOR]}


def _list_apps(after_s: float | None) -> tuple[JsonObject, float]:
    tool = declared_now("ListComputerApps")
    assert tool is not None
    with closing(connect()) as database:
        devices = Devices(database)
        devices.attach(
            "pc-1",
            name="Rowan's PC",
            platform="windows",
            connectors=[USERS_APPS],
            line=_StartingPc(after_s),
        )
        context = ToolContext(
            "s-1", MemoryStore(), database, services=ServiceContext(devices=devices)
        )
        call = tool.handler({}, context)
        assert not isinstance(call, str)
        said, took = _run(call)
    return json.loads(said), took


def test_a_call_the_desktop_answers_while_its_helper_starts_for_the_first_time_succeeds() -> None:
    said, took = _list_apps(after_s=FIRST_START_S)

    assert said.get("apps") == [CALCULATOR], said
    assert took == pytest.approx(FIRST_START_S, abs=0.01), took


def test_a_call_the_desktop_never_answers_fails_soon_after_the_desktops_own_longest_wait() -> None:
    said, took = _list_apps(after_s=None)

    assert "didn't answer within" in said["error"], said
    assert DESKTOP_LONGEST_S < took <= DESKTOP_LONGEST_S + 10, took
