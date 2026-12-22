"""Which coding harnesses are available: closed-source `claude_code` and `codex` stay off unless
config.yaml switches them on
(docs/adr/2026-11-13-the-users-own-coding-agents-are-off-until-a-legal-ok.md), while user-configured
open-source ACP harnesses are stored in `<atlas_home>/coding-harnesses.json`."""

import contextlib
import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from atlas import paths
from atlas.coding_agent_kinds import (
    AGENT_NAMES,
    ANTIGRAVITY,
    ATLAS,
    MAX_ACP_HARNESSES,
    OPEN_SOURCE_ACP_PRESETS,
    PI,
    USERS,
    AcpHarness,
    UsersAgent,
    acp_slug,
    is_acp_agent,
    validate_acp_harness,
)
from atlas.config_file import load, section

HARNESSES_FILENAME = "coding-harnesses.json"


def users_coding_agents_on() -> tuple[UsersAgent, ...]:
    """The user's own closed-source coding agents `coding_agents:` switches on, in `USERS`' order;
    each is off unless set to on. Read on every call, so a switch needs no restart."""
    switches = section(load(paths.config_file()), "coding_agents")
    return tuple(agent for agent in USERS if switches.get(agent) is True)


def harnesses_file() -> Path:
    return paths.atlas_home() / HARNESSES_FILENAME


def _string_list(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, list):
        return None
    items = cast(list[object], value)
    if not all(isinstance(each, str) for each in items):
        return None
    return tuple(cast(list[str], items))


def _parse_harness(raw: object) -> AcpHarness | None:
    if not isinstance(raw, dict):
        return None
    entry = cast(dict[str, object], raw)
    slug = entry.get("id")
    name = entry.get("name")
    command = entry.get("command")
    args = _string_list(entry.get("args", []))
    state_dirs = _string_list(entry.get("state_dirs", []))
    raw_model = entry.get("model")
    if (
        not isinstance(slug, str)
        or not isinstance(name, str)
        or not isinstance(command, str)
        or args is None
        or state_dirs is None
        or (raw_model is not None and not isinstance(raw_model, str))
    ):
        return None
    harness = AcpHarness(
        id=slug.strip(),
        name=name.strip(),
        command=command.strip(),
        args=args,
        state_dirs=state_dirs,
        model=raw_model.strip() if isinstance(raw_model, str) and raw_model.strip() else None,
    )
    if validate_acp_harness(harness) is not None:
        return None
    return harness


def configured_acp_harnesses() -> tuple[AcpHarness, ...]:
    """User-configured open-source ACP harnesses from `<atlas_home>/coding-harnesses.json`."""
    path = harnesses_file()
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    if not isinstance(raw, dict):
        return ()
    entries = cast(dict[str, object], raw).get("harnesses")
    if not isinstance(entries, list):
        return ()
    result: list[AcpHarness] = []
    seen: set[str] = set()
    for item in cast(list[object], entries):
        parsed = _parse_harness(item)
        if parsed is None or parsed.id in seen:
            continue
        seen.add(parsed.id)
        result.append(parsed)
        if len(result) >= MAX_ACP_HARNESSES:
            break
    return tuple(result)


def acp_harness(agent: str | None) -> AcpHarness | None:
    """Look up a configured ACP harness by `acp:<slug>` or raw `<slug>`."""
    if not isinstance(agent, str):
        return None
    slug = acp_slug(agent) or agent
    return next((each for each in configured_acp_harnesses() if each.id == slug), None)


def _write_harnesses(harnesses: tuple[AcpHarness, ...]) -> None:
    path = harnesses_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "harnesses": [
            {
                "id": each.id,
                "name": each.name,
                "command": each.command,
                "args": list(each.args),
                "state_dirs": list(each.state_dirs),
                **({"model": each.model} if each.model is not None else {}),
            }
            for each in harnesses
        ],
    }
    encoded = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".coding-harnesses.", suffix=".tmp", dir=path.parent)
    opened = False
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        opened = True
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(encoded)
        os.replace(tmp_name, path)
    except BaseException:
        if not opened:
            with contextlib.suppress(OSError):
                os.close(fd)
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def save_acp_harness(harness: AcpHarness) -> tuple[AcpHarness, ...]:
    """Validate and upsert one open-source ACP harness in `<atlas_home>/coding-harnesses.json`."""
    cleaned = AcpHarness(
        id=harness.id.strip(),
        name=harness.name.strip(),
        command=harness.command.strip(),
        args=tuple(harness.args),
        state_dirs=tuple(harness.state_dirs),
        model=harness.model.strip() if harness.model and harness.model.strip() else None,
    )
    if (error := validate_acp_harness(cleaned)) is not None:
        raise ValueError(error)
    existing = list(configured_acp_harnesses())
    replaced = False
    for index, current in enumerate(existing):
        if current.id == cleaned.id:
            existing[index] = cleaned
            replaced = True
            break
    if not replaced:
        if len(existing) >= MAX_ACP_HARNESSES:
            raise ValueError(f"At most {MAX_ACP_HARNESSES} custom ACP harnesses can be saved.")
        existing.append(cleaned)
    updated = tuple(existing)
    _write_harnesses(updated)
    return updated


def remove_acp_harness(slug_or_agent: str) -> tuple[AcpHarness, ...]:
    """Remove a configured ACP harness by slug or `acp:<slug>`."""
    slug = acp_slug(slug_or_agent) or slug_or_agent.strip()
    existing = configured_acp_harnesses()
    updated = tuple(each for each in existing if each.id != slug)
    if len(updated) != len(existing):
        _write_harnesses(updated)
    return updated


def offered_own_agents() -> tuple[str, ...]:
    """Every non-Atlas coding agent offered right now: built-in open-source Pi, closed-source
    agents switched on in config.yaml, and user-configured open-source ACP harnesses."""
    return (
        PI,
        *users_coding_agents_on(),
        *(each.agent_id for each in configured_acp_harnesses()),
    )


def offered_coding_agents() -> tuple[str, ...]:
    """Every coding agent a job may go to right now, Atlas's coding agent first."""
    return (ATLAS, *offered_own_agents())


def harness_spec_for(agent: str | None) -> AcpHarness | None:
    """The configured `AcpHarness` when `agent` is an active `acp:<slug>` id, else None."""
    if not is_acp_agent(agent):
        return None
    return acp_harness(agent)


def agent_display_name(agent: str) -> str:
    """Human-readable name for any built-in or configured ACP coding agent."""
    if agent in AGENT_NAMES:
        return AGENT_NAMES[agent]
    if (configured := acp_harness(agent)) is not None:
        return configured.name
    if (slug := acp_slug(agent)) is not None:
        return slug
    return agent


def coding_harnesses_fingerprint() -> str:
    """Short stable digest of configured ACP harnesses so frozen prompts refresh on change."""
    harnesses = configured_acp_harnesses()
    if not harnesses:
        return ""
    raw = json.dumps(
        [(each.id, each.name, each.command, list(each.args)) for each in harnesses],
        separators=(",", ":"),
    )
    return "acp:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


type CodeHarnessKind = Literal["atlas", "claude_code", "codex", "pi", "acp"]

_EXTRA_BIN_DIRS: tuple[str, ...] = (
    "~/.local/bin",
    "~/.bun/bin",
    "~/.cargo/bin",
    "~/.npm-global/bin",
    "/opt/homebrew/bin",
    "/usr/local/bin",
)


@dataclass(frozen=True)
class CodeHarnessDescriptor:
    """One harness selectable in an Atlas Code session."""

    id: str
    name: str
    kind: CodeHarnessKind
    command: str = ""
    args: tuple[str, ...] = ()
    description: str = ""
    default_model: str | None = None


_BUILT_IN_CODE_HARNESSES: tuple[CodeHarnessDescriptor, ...] = (
    CodeHarnessDescriptor(
        id=ATLAS,
        name="Atlas Code",
        kind="atlas",
        description="First-party Atlas coding harness with sandboxed tools and Code Mode",
    ),
    CodeHarnessDescriptor(
        id="claude_code",
        name="Claude Code",
        kind="claude_code",
        command="claude",
        description="Anthropic Claude Code CLI in this workspace",
    ),
    CodeHarnessDescriptor(
        id="codex",
        name="Codex",
        kind="codex",
        command="codex",
        description="OpenAI Codex CLI in this workspace",
    ),
    # Google's own program, unmodified, over the Agent Client Protocol: the one way its terms let a
    # Gemini plan work inside another app
    # (docs/adr/2026-12-22-work-carries-on-with-another-ai.md).
    CodeHarnessDescriptor(
        id=ANTIGRAVITY,
        name="Antigravity",
        kind="acp",
        command="agy",
        args=("acp",),
        description="Google Antigravity CLI in this workspace, on a Gemini plan",
    ),
    CodeHarnessDescriptor(
        id=PI,
        name="Pi",
        kind="pi",
        command="pi",
        description="Pi coding agent CLI in this workspace",
    ),
)


def find_code_harness_binary(command: str) -> Path | None:
    """Resolve an external coding harness executable on PATH or standard user bin directories."""
    cleaned = command.strip()
    if not cleaned:
        return None
    if "/" in cleaned or "\\" in cleaned:
        candidate = paths.expand_user_path(cleaned)
        return candidate if candidate.is_file() and os.access(candidate, os.X_OK) else None
    places = tuple(f"{folder}/{cleaned}" for folder in _EXTRA_BIN_DIRS)
    return paths.users_program(cleaned, places)


def code_harness_catalog() -> tuple[CodeHarnessDescriptor, ...]:
    """Ordered catalog of Atlas Code, built-in external CLIs, configured ACP harnesses, and
    open-source ACP presets (user-configured ACP entries override presets with the same slug)."""
    entries: list[CodeHarnessDescriptor] = list(_BUILT_IN_CODE_HARNESSES)
    seen: set[str] = {each.id for each in entries}
    for custom in configured_acp_harnesses():
        if custom.agent_id in seen:
            continue
        seen.add(custom.agent_id)
        entries.append(
            CodeHarnessDescriptor(
                id=custom.agent_id,
                name=custom.name,
                kind="acp",
                command=custom.command,
                args=custom.args,
                description=f"ACP harness ({custom.command})",
                default_model=custom.model,
            )
        )
    for preset in OPEN_SOURCE_ACP_PRESETS:
        if preset.agent_id in seen:
            continue
        seen.add(preset.agent_id)
        entries.append(
            CodeHarnessDescriptor(
                id=preset.agent_id,
                name=preset.name,
                kind="acp",
                command=preset.command,
                args=preset.args,
                description=f"Open-source ACP harness ({preset.command})",
                default_model=preset.model,
            )
        )
    return tuple(entries)


def resolve_code_harness(harness_id: str) -> CodeHarnessDescriptor | None:
    """Look up a `CodeHarnessDescriptor` by id (`atlas`, `claude_code`, `codex`, `pi`, `acp:*`)."""
    cleaned = harness_id.strip()
    return next((each for each in code_harness_catalog() if each.id == cleaned), None)
