"""How much of the user's own Claude and ChatGPT plans is used, as each plan's program says it:
Claude Code's `get_usage` (the figures of its own /usage) and Codex's `account/rateLimits/read`.
Neither spends a turn or a token (docs/adr/2026-12-22-atlas-shows-what-is-left-of-each-plan.md)."""

import asyncio
import json
import logging
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

from atlas import paths
from atlas.harness import (
    claude_subscription,
    codex_program,
    codex_subscription,
    subscription_choice,
)
from atlas.harness.claude_subscription import ClaudeSignIn
from atlas.harness.codex_app_server import CodexBroke
from atlas.harness.warm_chat_sessions import sign_in_digest
from atlas.store.model_keys import SignInFolder, SubscriptionName
from atlas.store.sessions import JsonObject

logger = logging.getLogger(__name__)

# A reading is at most this old when it is asked for; asked again sooner, the last one answers.
FRESH_SECONDS = 60.0
_LONGEST_SECONDS = 20.0
_CLOSING_SECONDS = 3.0
_LONGEST_LINE = 8 * 1024 * 1024
_HOUR, _DAY = 60, 24 * 60
_WEEK = 7 * _DAY

# Claude Code as a program that only answers questions: no tools, none of the user's settings or
# servers, and nothing kept of it.
_ASKED_ONLY = (
    "-p",
    "--input-format",
    "stream-json",
    "--output-format",
    "stream-json",
    "--verbose",
    "--no-session-persistence",
    "--strict-mcp-config",
    "--setting-sources",
    "",
    "--tools",
    "",
)


@dataclass(frozen=True)
class Window:
    """One limit of a plan: what it is called, how much of it is used (0 to 100), when it starts
    again (Unix seconds; None when the plan didn't say), and the one model it is for (None: all of
    them)."""

    label: str
    used_percent: float
    resets_at: float | None
    model: str | None = None


@dataclass(frozen=True)
class Reading:
    """A plan's limits as its program gave them at `read_at` (Unix seconds)."""

    windows: tuple[Window, ...]
    read_at: float


type _Key = tuple[SubscriptionName, str]
# When each plan was last asked, and the last reading it gave (None: it never has).
_last: dict[_Key, tuple[float, Reading | None]] = {}
_asking: dict[_Key, asyncio.Lock] = {}


def forget_readings() -> None:
    """Every reading goes when a plan is connected, swapped or left: the next one may be of another
    account."""
    _last.clear()
    _asking.clear()


async def read(
    name: SubscriptionName, sign_in: ClaudeSignIn, *, now: Callable[[], float]
) -> Reading | None:
    """The plan's limits, at most `FRESH_SECONDS` old. When its program can't say, the last it gave,
    at the time it gave it; None when it never has."""
    key: _Key = (name, sign_in_digest(sign_in))
    # One program at a time for a plan: whoever asks meanwhile gets the same reading.
    async with _asking.setdefault(key, asyncio.Lock()):
        return await _read(key, sign_in, now=now)


async def used_up_until(name: SubscriptionName, *, now: Callable[[], float]) -> float | None:
    """When the plan the program on this computer is signed in to can be used again, asked anew:
    the last reset among its limits used up. None when it can't say, or none is."""
    _last.pop((name, "program"), None)
    reading = await read(name, "program", now=now)
    ends = [
        each.resets_at
        for each in (reading.windows if reading is not None else ())
        if each.used_percent >= 100 and each.resets_at is not None and each.resets_at > now()
    ]
    return max(ends) if ends else None


async def _read(key: _Key, sign_in: ClaudeSignIn, *, now: Callable[[], float]) -> Reading | None:
    name = key[0]
    asked = time.monotonic()  # real clock: how old a reading of the outside program is
    kept = _last.get(key)
    if kept is not None and asked - kept[0] < FRESH_SECONDS:
        return kept[1]
    if subscription_choice.atlas_folder_gone(name, sign_in):
        return None
    windows: tuple[Window, ...] | None = None
    try:
        async with asyncio.timeout(_LONGEST_SECONDS):
            if name == "claude":
                windows = await _claude(sign_in)
            else:
                windows = await _chatgpt("atlas" if sign_in == "atlas" else "program")
    except (OSError, TimeoutError, ValueError, CodexBroke) as error:
        logger.info("%s couldn't say how much is used: %s", name, type(error).__name__)
    before = kept[1] if kept is not None else None
    reading = Reading(windows, now()) if windows is not None else before
    _last[key] = (asked, reading)
    return reading


async def _claude(sign_in: ClaudeSignIn) -> tuple[Window, ...] | None:
    claude = claude_subscription.users_claude()
    if claude is None:
        return None
    program = await asyncio.create_subprocess_exec(
        claude,
        *_ASKED_ONLY,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=claude_subscription.own_environment(sign_in),
        cwd=paths.atlas_home(),
        limit=_LONGEST_LINE,
    )
    try:
        return _claude_windows(await _claude_says(program))
    finally:
        await _end(program)


async def _claude_says(program: asyncio.subprocess.Process) -> JsonObject:
    """Claude Code's answer to `get_usage`; empty when it ends without one or refuses."""
    assert program.stdin is not None and program.stdout is not None
    # `skip_behaviors`: without it, Claude Code reads a week of the user's transcripts to answer.
    request = {"subtype": "get_usage", "skip_behaviors": True}
    asked = {"type": "control_request", "request_id": "usage", "request": request}
    program.stdin.write((json.dumps(asked) + "\n").encode())
    await program.stdin.drain()
    while line := await program.stdout.readline():
        said: object = json.loads(line) if line.lstrip().startswith(b"{") else None
        match said:
            case {"type": "control_response", "response": {"request_id": "usage"}}:
                answer = cast(JsonObject, cast(JsonObject, said)["response"])
                found = answer.get("response")
                return cast(JsonObject, found) if isinstance(found, dict) else {}
            case _:
                pass
    return {}


async def _end(program: asyncio.subprocess.Process) -> None:
    if program.stdin is not None:
        program.stdin.close()
    try:
        await asyncio.wait_for(program.wait(), _CLOSING_SECONDS)
    except TimeoutError:
        with suppress(ProcessLookupError):
            program.kill()
        await program.wait()


async def _chatgpt(sign_in: SignInFolder) -> tuple[Window, ...] | None:
    codex = codex_subscription.users_codex()
    if codex is None:
        return None
    with codex_subscription.work_folder() as folder:
        async with codex_program.opened(codex, Path(folder), sign_in) as opened:
            if opened.account != "chatgpt":
                return None
            return codex_windows(await opened.connection.request("account/rateLimits/read", {}))


def _claude_windows(said: JsonObject) -> tuple[Window, ...] | None:
    """The limits in Claude Code's `get_usage` (2.1.333): the 5-hour one once it has begun, the
    week's, and the week's for a model that has its own. None when it gives none, as for a pasted
    token, which can't see them."""
    limits = said.get("rate_limits")
    if not isinstance(limits, dict):
        return None
    limits = cast(JsonObject, limits)
    found = [
        _claude_window("5-hour limit", limits.get("five_hour")),
        _claude_window("Weekly limit", limits.get("seven_day")),
    ]
    scoped = limits.get("model_scoped")
    for each in cast(list[object], scoped) if isinstance(scoped, list) else []:
        match each:
            case {"display_name": str() as named} if named:
                found.append(_claude_window("Weekly limit", each, model=named))
            case _:
                pass
    return tuple(each for each in found if each is not None)


def _claude_window(label: str, said: object, *, model: str | None = None) -> Window | None:
    if not isinstance(said, dict):
        return None
    said = cast(JsonObject, said)
    used, resets = _number(said.get("utilization")), said.get("resets_at")
    if used is None:
        return None
    try:
        at = datetime.fromisoformat(resets).timestamp() if isinstance(resets, str) else None
    except ValueError:
        at = None
    return Window(label, _percent(used), at, model)


def codex_windows(said: JsonObject) -> tuple[Window, ...] | None:
    """The limits in Codex's `account/rateLimits/read` (0.172.0), the shorter first; None when it
    gives none."""
    limits = said.get("rateLimits")
    if not isinstance(limits, dict):
        return None
    found: list[tuple[float, Window]] = []
    for key in ("primary", "secondary"):
        window = cast(JsonObject, limits).get(key)
        if not isinstance(window, dict):
            continue
        window = cast(JsonObject, window)
        used, minutes = (
            _number(window.get("usedPercent")),
            _number(window.get("windowDurationMins")),
        )
        if used is None:
            continue
        label = _length(minutes)
        found.append((minutes or 0, Window(label, _percent(used), _number(window.get("resetsAt")))))
    return tuple(window for _, window in sorted(found, key=lambda each: each[0])) or None


def _length(minutes: float | None) -> str:
    """What a limit that lasts `minutes` is called."""
    if not minutes:
        return "Limit"
    if minutes == _WEEK:
        return "Weekly limit"
    if minutes >= _DAY:
        return f"{round(minutes / _DAY)}-day limit"
    if minutes >= _HOUR:
        return f"{round(minutes / _HOUR)}-hour limit"
    return f"{round(minutes)}-minute limit"


def _number(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _percent(used: float) -> float:
    return round(min(100.0, max(0.0, used)), 1)
