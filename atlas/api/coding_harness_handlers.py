"""Coding harness Settings over /ws (`coding_harness.*`): read available built-in and custom
open-source coding harnesses, set the default harness and run location, and save or remove custom
ACP harnesses."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, cast

from atlas import config
from atlas.api.contracts.coding_harnesses import (
    CodingHarnessesReadParams,
    CodingHarnessesView,
    CodingHarnessItem,
    CodingHarnessPreset,
    CodingHarnessRemoveParams,
    CodingHarnessSaveParams,
    CodingHarnessSetDefaultParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.coding_agent_kinds import (
    ATLAS,
    CLOUD_COMPUTER,
    DEFAULT_AGENT,
    KINDS,
    MAC,
    OPEN_SOURCE_ACP_PRESETS,
    PI,
    TAKES_CODING_JOBS,
    AcpHarness,
    acp_slug,
)
from atlas.config_coding_agents import (
    configured_acp_harnesses,
    offered_coding_agents,
    remove_acp_harness,
    save_acp_harness,
    users_coding_agents_on,
)
from atlas.devices.devices import NotAnswered, Refused
from atlas.store import coding_agent_choices

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_COMMANDS = "mac_commands"
_CHECK_S = 3.0

_PRESET_DESCRIPTIONS: dict[str, str] = {
    "opencode": "Open-source terminal coding agent speaking native ACP.",
    "openhands": "OpenHands SDK coding agent speaking native ACP.",
    "qwen": "Qwen Code open-source coding CLI speaking native ACP.",
    "hermes": "Nous Research Hermes coding agent speaking native ACP.",
    "kimi": "Kimi CLI coding agent speaking native ACP.",
    "goose": "Block's open-source Rust coding agent speaking native ACP.",
    "cline": "Open-source autonomous coding CLI speaking native ACP.",
    "gemini": "Google Gemini CLI coding agent speaking experimental ACP.",
    "claude-acp": "Claude Code driven via the open-source Agent Client Protocol adapter.",
    "codex-acp": "Codex CLI driven via the open-source Agent Client Protocol adapter.",
    "amp": "Sourcegraph Amp coding agent speaking native ACP.",
}

_PRESET_INSTALL_HINTS: dict[str, str] = {
    "opencode": "curl -fsSL https://opencode.ai/install | bash",
    "openhands": "uv tool install openhands --python 3.12",
    "qwen": "npm install -g @qwen-code/qwen-code",
    "hermes": "curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash",
    "kimi": "uv tool install kimi-cli",
    "goose": "brew install block-goose-cli",
    "cline": "npm install -g cline",
    "gemini": "npm install -g @google/gemini-cli",
    "claude-acp": "npm install -g @agentclientprotocol/claude-agent-acp",
    "codex-acp": "npm install -g @agentclientprotocol/codex-acp",
    "amp": "npm install -g @sourcegraph/amp",
}


async def _probe_installed(
    connection: RpcConnection, commands: list[str]
) -> tuple[bool, str | None, dict[str, bool]]:
    candidates = [
        device
        for device in connection.devices.switched_on(_COMMANDS)
        if device.platform in TAKES_CODING_JOBS
    ]
    if not candidates:
        return False, None, {}
    target = candidates[0]
    unique = list(dict.fromkeys(cmd for cmd in commands if cmd))
    if not unique:
        return True, target.name, {}
    with contextlib.suppress(NotAnswered, Refused, OSError, ValueError):
        raw = await connection.devices.ask(
            _COMMANDS,
            "coding.check",
            {"commands": unique},
            within_s=_CHECK_S,
            device_id=target.device_id,
            changes=False,
        )
        installed_raw = raw.result.get("installed")
        if isinstance(installed_raw, dict):
            return (
                True,
                target.name,
                {str(k): bool(v) for k, v in cast(dict[str, object], installed_raw).items()},
            )
    return True, target.name, {}


def _builtin_items(
    choices: coding_agent_choices.Choices,
    has_cloud: bool,
    enabled_closed: tuple[str, ...],
    connected: bool,
    installed_map: dict[str, bool],
) -> list[CodingHarnessItem]:
    items: list[CodingHarnessItem] = [
        CodingHarnessItem(
            id=PI,
            slug=None,
            kind="pi",
            name=KINDS[PI].name,
            summary=(
                "Open-source Pi harness, installed automatically and routed through Atlas's model."
            ),
            command="pi",
            args=["--mode", "rpc"],
            state_dirs=[".pi"],
            model=None,
            place=choices.place(PI),
            installed=True,
            builtin=True,
            removable=False,
        ),
        CodingHarnessItem(
            id=ATLAS,
            slug=None,
            kind="atlas",
            name=KINDS[ATLAS].name,
            summary="Built-in OpenCode harness routed through Atlas's configured AI model.",
            command="opencode",
            args=[],
            state_dirs=[],
            model=None,
            place=CLOUD_COMPUTER if has_cloud else MAC,
            installed=True,
            builtin=True,
            removable=False,
        ),
    ]
    for closed in enabled_closed:
        cmd = "claude" if closed == "claude_code" else "codex"
        kind = "claude_code" if closed == "claude_code" else "codex"
        items.append(
            CodingHarnessItem(
                id=closed,
                slug=None,
                kind=kind,
                name=KINDS[kind].name,
                summary=f"Enabled via config.yaml (coding_agents.{closed}: on).",
                command=cmd,
                args=[],
                state_dirs=[],
                model=None,
                place=choices.place(closed),
                installed=installed_map.get(cmd) if connected else None,
                builtin=True,
                removable=False,
            )
        )
    return items


def _acp_items(
    choices: coding_agent_choices.Choices,
    acp_list: tuple[AcpHarness, ...],
    connected: bool,
    installed_map: dict[str, bool],
) -> list[CodingHarnessItem]:
    return [
        CodingHarnessItem(
            id=harness.agent_id,
            slug=harness.id,
            kind="acp",
            name=harness.name,
            summary=_PRESET_DESCRIPTIONS.get(
                harness.id,
                f"Custom open-source ACP harness ({' '.join([harness.command, *harness.args])}).",
            ),
            command=harness.command,
            args=list(harness.args),
            state_dirs=list(harness.state_dirs),
            model=harness.model,
            place=choices.place(harness.agent_id),
            installed=installed_map.get(harness.command) if connected else None,
            install_hint=_PRESET_INSTALL_HINTS.get(harness.id),
            builtin=False,
            removable=True,
        )
        for harness in acp_list
    ]


def _presets(*, connected: bool, installed_map: dict[str, bool]) -> list[CodingHarnessPreset]:
    return [
        CodingHarnessPreset(
            id=preset.id,
            name=preset.name,
            command=preset.command,
            args=list(preset.args),
            state_dirs=list(preset.state_dirs),
            description=_PRESET_DESCRIPTIONS.get(
                preset.id, f"Open-source ACP harness ({preset.command})."
            ),
            install_hint=_PRESET_INSTALL_HINTS.get(preset.id),
            installed=installed_map.get(preset.command) if connected else None,
        )
        for preset in OPEN_SOURCE_ACP_PRESETS
    ]


async def _view(connection: RpcConnection) -> CodingHarnessesView:
    choices = coding_agent_choices.read(connection.database)
    has_cloud = config.has_cloud_computer()
    enabled_closed = users_coding_agents_on()
    acp_list = configured_acp_harnesses()
    offered = set(offered_coding_agents())
    default_agent = choices.default if choices.default in offered else DEFAULT_AGENT

    commands_to_check = [
        *(each.command for each in acp_list),
        *(preset.command for preset in OPEN_SOURCE_ACP_PRESETS),
        *("claude" if closed == "claude_code" else "codex" for closed in enabled_closed),
    ]
    connected, computer_name, installed_map = await _probe_installed(connection, commands_to_check)
    items = [
        *_builtin_items(choices, has_cloud, enabled_closed, connected, installed_map),
        *_acp_items(choices, acp_list, connected, installed_map),
    ]
    default_place = (
        choices.place(default_agent)
        if default_agent != ATLAS and choices.place(default_agent) is not None
        else (CLOUD_COMPUTER if has_cloud else MAC)
    )
    return CodingHarnessesView(
        default_agent=default_agent,
        default_place=default_place or MAC,
        has_cloud_computer=has_cloud,
        computer_connected=connected,
        computer_name=computer_name,
        harnesses=items,
        presets=_presets(connected=connected, installed_map=installed_map),
    )


async def read(connection: RpcConnection, params: CodingHarnessesReadParams) -> CodingHarnessesView:
    del params
    return await _view(connection)


async def set_default(
    connection: RpcConnection, params: CodingHarnessSetDefaultParams
) -> CodingHarnessesView:
    offered = set(offered_coding_agents())
    if params.agent not in offered:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            f"Coding harness {params.agent!r} isn't available.",
        )
    if params.place == CLOUD_COMPUTER and not config.has_cloud_computer():
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "No cloud computer is configured for this Atlas profile.",
        )
    now = connection.accounts.clock().timestamp()
    coding_agent_choices.make_default(connection.database, params.agent, now=now)
    if params.agent != ATLAS and params.place is not None:
        coding_agent_choices.remember_place(
            connection.database, params.agent, params.place, now=now
        )
    return await _view(connection)


async def save(connection: RpcConnection, params: CodingHarnessSaveParams) -> CodingHarnessesView:
    slug = acp_slug(params.id) or params.id.strip()
    harness = AcpHarness(
        id=slug,
        name=params.name.strip(),
        command=params.command.strip(),
        args=tuple(each.strip() for each in params.args if each.strip()),
        state_dirs=tuple(each.strip() for each in params.state_dirs if each.strip()),
        model=params.model.strip() if params.model and params.model.strip() else None,
    )
    try:
        save_acp_harness(harness)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    return await _view(connection)


async def remove(
    connection: RpcConnection, params: CodingHarnessRemoveParams
) -> CodingHarnessesView:
    slug = acp_slug(params.id) or params.id.strip()
    remove_acp_harness(slug)
    coding_agent_choices.forget(connection.database, f"acp:{slug}")
    return await _view(connection)


CODING_HARNESS_ANSWERS = (
    rpc(
        "coding_harness.read",
        read,
        (
            "Read the user's coding harnesses (built-in OpenCode, Pi, any enabled closed-source"
            " agents, and configured open-source ACP harnesses), the default harness and run"
            " location, and quick-fill ACP presets."
        ),
    ),
    rpc(
        "coding_harness.set_default",
        set_default,
        (
            "Set the default coding harness and optionally its remembered run location (mac or"
            " cloud_computer)."
        ),
    ),
    rpc(
        "coding_harness.save",
        save,
        ("Validate and save (create or update) a user-configured open-source ACP coding harness."),
    ),
    rpc(
        "coding_harness.remove",
        remove,
        (
            "Remove a user-configured ACP coding harness and revert the default to Pi if it was"
            " selected."
        ),
    ),
)
