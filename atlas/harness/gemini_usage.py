"""How much of the user's Gemini plan is used, as Antigravity's `agy usage` says it: no turn, no
tokens (docs/adr/2026-12-22-atlas-shows-what-is-left-of-each-plan.md)."""

import asyncio
import json
import re
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import cast

from atlas import config_coding_agents, paths
from atlas.harness.plan_windows import Window, number, percent
from atlas.store.sessions import JsonObject

# The first whose `usage` signs in silently. An older one's may open the browser to sign in, or
# spend a turn, so it is never asked.
_FIRST = (1, 5, 22)
_CLOSING_SECONDS = 3.0
_LENGTHS = {"5h": "5-hour limit", "weekly": "Weekly limit"}


async def windows() -> tuple[Window, ...] | None:
    """The plan's limits; None when Antigravity isn't here, is too old to be asked, is signed out or
    gave an answer Atlas can't read."""
    agy = config_coding_agents.find_code_harness_binary("agy")
    if agy is None or not _new_enough(await _says(agy, "--version")):
        return None
    return agy_windows(_object(json.loads(await _says(agy, "usage", "--output-format", "json"))))


async def _says(agy: Path, *asked: str) -> str:
    program = await asyncio.create_subprocess_exec(
        agy,
        *asked,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={
            **paths.program_environment(),
            "HOME": str(paths.expand_user_path("~")),
            "AGY_CLI_DISABLE_AUTO_UPDATE": "true",
        },
        cwd=paths.atlas_home(),
    )
    try:
        said, _ = await program.communicate()
        return said.decode(errors="replace")
    finally:
        if program.returncode is None:
            with suppress(ProcessLookupError):
                program.kill()
            await asyncio.wait_for(program.wait(), _CLOSING_SECONDS)


def _new_enough(said: str) -> bool:
    found = re.search(r"(\d+)\.(\d+)\.(\d+)", said)
    return found is not None and tuple(int(each) for each in found.groups()) >= _FIRST


def agy_windows(said: JsonObject) -> tuple[Window, ...] | None:
    """The limits in `agy usage --output-format json`, the shorter first: the Gemini models' as the
    plan's own, any other group's under its name. None when it isn't such an answer. A limit marked
    `disabled` isn't counted by the plan, so it is left out rather than shown as unused."""
    command = _object(said.get("command"))
    if said.get("status") != "SUCCESS" or command.get("name") != "usage":
        return None
    found: list[Window] = []
    for group in map(_object, _list(_object(command.get("data")).get("groups"))):
        name = group.get("name")
        if not isinstance(name, str):
            continue
        model = None if "gemini" in name.lower() else name
        limits = (_window(_object(each), model) for each in _list(group.get("buckets")))
        found.extend(each for each in limits if each is not None)
    order = list(_LENGTHS.values())
    found.sort(key=lambda each: (each.model is not None, _place(order, each.label)))
    return tuple(found) or None


def _place(order: list[str], label: str) -> int:
    return order.index(label) if label in order else len(order)


def _object(said: object) -> JsonObject:
    return cast(JsonObject, said) if isinstance(said, dict) else {}


def _list(said: object) -> list[object]:
    return cast(list[object], said) if isinstance(said, list) else []


def _window(said: JsonObject, model: str | None) -> Window | None:
    left = number(said.get("remaining_fraction"))
    if left is None or said.get("disabled") is True:
        return None
    length = said.get("window")
    label = _LENGTHS.get(length, "Limit") if isinstance(length, str) else "Limit"
    return Window(label, percent((1 - left) * 100), _resets(said.get("reset_time")), model)


def _resets(said: object) -> float | None:
    """Unix seconds; None for the year 1970 it gives when no reset is due."""
    try:
        at = datetime.fromisoformat(said).timestamp() if isinstance(said, str) else 0
    except ValueError:
        return None
    return at if at > 0 else None
