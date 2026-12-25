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
_VERSION_RE = re.compile(r"(?:^|[\sv/])(\d+)\.(\d+)(?:\.(\d+))?")
_DURATION_RE = re.compile(r"^(\d+)([hd])$")
_LENGTHS = {
    "1h": "1-hour limit",
    "hourly": "1-hour limit",
    "5h": "5-hour limit",
    "1d": "Daily limit",
    "24h": "Daily limit",
    "daily": "Daily limit",
    "7d": "Weekly limit",
    "weekly": "Weekly limit",
    "30d": "Monthly limit",
    "monthly": "Monthly limit",
}
_LABEL_ORDER = ("1-hour limit", "5-hour limit", "Daily limit", "Weekly limit", "Monthly limit")


def installed() -> bool:
    """Whether the Antigravity CLI (`agy`) is installed on this computer."""
    return config_coding_agents.find_code_harness_binary("agy") is not None


def is_supported_version(said: str) -> bool:
    """Whether `agy --version` output names a version >= 1.5.22 (tolerates v-prefix, 2-part
    versions, and prerelease suffixes)."""
    found = _VERSION_RE.search(said)
    if found is None:
        return False
    major, minor, patch = int(found.group(1)), int(found.group(2)), int(found.group(3) or 0)
    return (major, minor, patch) >= _FIRST


def _parse_json_object(raw: str) -> JsonObject:
    stripped = raw.strip()
    if not stripped:
        return {}
    try:
        return _object(json.loads(stripped))
    except ValueError:
        pass
    for line in stripped.splitlines():
        candidate = line.strip()
        if candidate.startswith("{"):
            with suppress(ValueError):
                parsed = _object(json.loads(candidate))
                if parsed:
                    return parsed
    start = stripped.find("{")
    if start >= 0:
        with suppress(ValueError):
            return _object(json.loads(stripped[start:]))
    return {}


async def windows() -> tuple[Window, ...] | None:
    """The plan's limits; None when Antigravity isn't here, is too old to be asked, is signed out or
    gave an answer Atlas can't read."""
    agy = config_coding_agents.find_code_harness_binary("agy")
    if agy is None or not is_supported_version(await _says(agy, "--version")):
        return None
    return agy_windows(_parse_json_object(await _says(agy, "usage", "--output-format", "json")))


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


def _duration_hours(label: str) -> float:
    if label == "Daily limit":
        return 24.0
    if label == "Weekly limit":
        return 7 * 24.0
    if label == "Monthly limit":
        return 30 * 24.0
    if match := re.match(r"^(\d+)-hour limit$", label):
        return float(match.group(1))
    if match := re.match(r"^(\d+)-day limit$", label):
        return float(match.group(1)) * 24.0
    return float("inf")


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
    found.sort(
        key=lambda each: (each.model is not None, _duration_hours(each.label), _place(each.label))
    )
    return tuple(found) or None


def _place(label: str) -> int:
    return _LABEL_ORDER.index(label) if label in _LABEL_ORDER else len(_LABEL_ORDER)


def _object(said: object) -> JsonObject:
    return cast(JsonObject, said) if isinstance(said, dict) else {}


def _list(said: object) -> list[object]:
    return cast(list[object], said) if isinstance(said, list) else []


def _label_for(length: object) -> str:
    if not isinstance(length, str):
        return "Limit"
    cleaned = length.strip().lower()
    if cleaned in _LENGTHS:
        return _LENGTHS[cleaned]
    if match := _DURATION_RE.match(cleaned):
        count, unit = int(match.group(1)), match.group(2)
        if count > 0:
            return f"{count}-hour limit" if unit == "h" else f"{count}-day limit"
    return "Limit"


def _used_percent(said: JsonObject) -> float | None:
    if (left := number(said.get("remaining_fraction"))) is not None:
        return percent((1 - left) * 100)
    if (used_fraction := number(said.get("used_fraction"))) is not None:
        return percent(used_fraction * 100)
    if (used_pct := number(said.get("used_percent"))) is not None:
        return percent(used_pct)
    return None


def _window(said: JsonObject, model: str | None) -> Window | None:
    used = _used_percent(said)
    if used is None or said.get("disabled") is True:
        return None
    return Window(_label_for(said.get("window")), used, _resets(said.get("reset_time")), model)


def _resets(said: object) -> float | None:
    """Unix seconds; None for the year 1970 it gives when no reset is due."""
    if (numeric := number(said)) is not None:
        return numeric / 1000.0 if numeric > 10_000_000_000 else (numeric if numeric > 0 else None)
    try:
        at = datetime.fromisoformat(said).timestamp() if isinstance(said, str) else 0
    except ValueError:
        return None
    return at if at > 0 else None
