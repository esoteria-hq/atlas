"""Installed version checks, latest release checks, and update commands for Claude Code and Codex
(used by Settings › Models › Language so users know when a CLI update unlocks newer models)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path
from typing import cast

import httpx2

from atlas.harness import claude_subscription, codex_program, plan_installs
from atlas.store.model_keys import SubscriptionName

logger = logging.getLogger(__name__)

_VERSION_RE = re.compile(r"(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)")
_VERSION_SECONDS = 5.0
_FETCH_SECONDS = 5.0
_LATEST_TTL_SECONDS = 600.0

_CODEX_NPM_LATEST = "https://registry.npmjs.org/@openai/codex/latest"
_CLAUDE_LATEST = "https://downloads.claude.ai/claude-code-releases/latest"

_latest_cache: dict[SubscriptionName, tuple[float, str | None]] = {}
_transport: list[httpx2.AsyncBaseTransport | None] = [None]


def clear_cache() -> None:
    _latest_cache.clear()


def use_http(transport: httpx2.AsyncBaseTransport | None) -> None:
    """Replace outbound HTTP for latest-version lookups (tests); None uses the real network."""
    _transport[0] = transport
    _latest_cache.clear()


def parse_version(text: str | None) -> str | None:
    """Extract the first semver token (e.g. '0.174.0' or '2.1.341') from CLI or HTTP output."""
    if not isinstance(text, str):
        return None
    found = _VERSION_RE.search(text)
    return found.group(1) if found else None


def _semver_key(version: str) -> tuple[int, int, int, int] | None:
    core, sep, _pre = version.partition("-")
    parts = core.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    # Stable release (1) sorts above prerelease (0) of the same major.minor.patch.
    return (int(parts[0]), int(parts[1]), int(parts[2]), 0 if sep else 1)


def is_newer(latest: str | None, installed: str | None) -> bool:
    """Whether `latest` is strictly newer than `installed` by numeric semver comparison."""
    if not latest or not installed:
        return False
    latest_key, installed_key = _semver_key(latest), _semver_key(installed)
    if latest_key is None or installed_key is None:
        return False
    return latest_key > installed_key


async def installed_version(
    name: SubscriptionName,
    program: Path | None,
    *,
    reported: str | None = None,
) -> str | None:
    """Installed version of Claude Code or Codex, preferring an already-reported Codex version."""
    if parsed := parse_version(reported):
        return parsed
    if program is None:
        return None
    env = (
        codex_program.environment("program")
        if name == "chatgpt"
        else claude_subscription.own_environment("program")
    )
    try:
        proc = await asyncio.create_subprocess_exec(
            program,
            "--version",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
            cwd=program.parent,
        )
    except OSError:
        return None
    try:
        async with asyncio.timeout(_VERSION_SECONDS):
            out, _ = await proc.communicate()
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return None
    if proc.returncode != 0:
        return None
    return parse_version(out.decode("utf-8", errors="replace"))


async def latest_version(name: SubscriptionName, *, refresh: bool = False) -> str | None:
    """Latest published release of Codex or Claude Code, cached with a 10-minute TTL."""
    now = time.monotonic()  # real clock: cache expiry for CLI latest-version check
    if not refresh:
        cached = _latest_cache.get(name)
        if cached is not None and now - cached[0] < _LATEST_TTL_SECONDS:
            return cached[1]
    url = _CODEX_NPM_LATEST if name == "chatgpt" else _CLAUDE_LATEST
    version: str | None = None
    try:
        async with httpx2.AsyncClient(
            transport=_transport[0], timeout=_FETCH_SECONDS, follow_redirects=True
        ) as client:
            response = await client.get(url)
        if response.status_code == 200:
            if name == "chatgpt":
                payload: object = json.loads(response.content)
                if isinstance(payload, dict):
                    raw = cast(dict[str, object], payload).get("version")
                    version = parse_version(raw if isinstance(raw, str) else None)
            else:
                version = parse_version(response.text)
    except (httpx2.HTTPError, ValueError, OSError) as error:
        logger.debug("latest %s version check failed: %s", name, type(error).__name__)
    _latest_cache[name] = (now, version)
    return version


def update_command(name: SubscriptionName, program: Path | None, on: str | None = None) -> str:
    """The shell command that updates `name`'s CLI, matched to how `program` was installed."""
    computer = on or plan_installs.computer()
    normalized = _resolved_path(program).replace("\\", "/").lower()
    if name == "claude":
        return _claude_update_command(normalized)
    return _codex_update_command(normalized, windows=computer.startswith("win32"))


def _claude_update_command(normalized: str) -> str:
    if "node_modules/@anthropic-ai/claude-code" in normalized:
        return "npm install -g @anthropic-ai/claude-code@latest"
    if "/cellar/" in normalized or "/caskroom/" in normalized:
        return "brew upgrade --cask claude-code"
    return "claude update"


def _codex_update_command(normalized: str, *, windows: bool) -> str:
    if "node_modules/@openai/codex" in normalized:
        return "npm install -g @openai/codex@latest"
    if "/cellar/" in normalized or "/caskroom/" in normalized:
        return "brew upgrade codex"
    if windows:
        return "npm install -g @openai/codex@latest"
    return "curl -fsSL https://chatgpt.com/codex/install.sh | sh"


def _resolved_path(program: Path | None) -> str:
    if program is None:
        return ""
    try:
        return str(program.resolve())
    except OSError:
        return str(program)
