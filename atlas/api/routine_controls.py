"""The controls a run's tools hand to the engine (`ToolContext.routine_control`), one row per tool
name: a new control is a row in `CONTROLS`; a name with no row is a routine's own control."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from atlas.api import (
    brief_chat,
    item_cards,
    open_items_control,
    playbooks,
    rolodex_undone,
    round_wake_ups,
    routine_chat,
    source_handlers,
    teammate_tools,
)
from atlas.api.contracts.teammates import TeammateChangedPayload
from atlas.api.live_sessions import LiveSessions
from atlas.api.ws import Accounts
from atlas.harness.agent import Agent
from atlas.store import connector_instructions
from atlas.tool_names import MANAGE_PLAYBOOK
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.teammates import TEAMMATE_TOOLS

Control = Callable[[Agent, Accounts, str, JsonObject, ToolContext], Awaitable[str]]


@dataclass(frozen=True)
class ControlRuntime:
    """Engine services handed into tool controls (`agent`, `accounts`, live `sessions`)."""

    agent: Agent
    accounts: Accounts
    sessions: LiveSessions | None = None


async def run(runtime: ControlRuntime, tool: str, args: JsonObject, context: ToolContext) -> str:
    """Run `tool`'s control with engine `runtime` (including live session broadcasts)."""
    if tool == "teammate_memory_changed":
        teammate_id = args.get("teammate_id")
        if runtime.sessions is not None and isinstance(teammate_id, str):
            runtime.sessions.tell_every_client(TeammateChangedPayload(teammate_id=teammate_id))
        return "{}"
    if tool in TEAMMATE_TOOLS:
        return await teammate_tools.invoke(
            runtime.agent, tool, args, context, live_sessions=runtime.sessions
        )
    if tool not in CONTROLS:
        connection = routine_chat.ToolConnection(
            context.database,
            runtime.agent,
            runtime.accounts,
            context.services.devices,
            runtime.sessions,
        )
        return await routine_chat.invoke_with_connection(connection, tool, args, context)
    return await invoke(runtime.agent, runtime.accounts, tool, args, context)


async def invoke(
    agent: Agent, accounts: Accounts, tool: str, args: JsonObject, context: ToolContext
) -> str:
    """Run `tool`'s control; a tool with no row goes to `routine_chat`, which refuses names it
    doesn't know."""
    if tool == "teammate_memory_changed":
        return "{}"
    if tool in TEAMMATE_TOOLS:
        return await teammate_tools.invoke(agent, tool, args, context)
    return await CONTROLS.get(tool, routine_chat.invoke)(agent, accounts, tool, args, context)


async def _connector_status(
    agent: Agent, accounts: Accounts, tool: str, args: JsonObject, context: ToolContext
) -> str:
    inventory = source_handlers.describe(
        context.database, context.services.devices, context.clock().timestamp()
    )
    provider = args.get("server_id")
    return json.dumps(
        {
            "catalogue": [
                entry.model_dump()
                for entry in inventory.catalogue
                if not isinstance(provider, str) or entry.provider == provider
            ],
            "connections": [
                entry.model_dump()
                for entry in inventory.connections
                if not isinstance(provider, str) or entry.provider == provider
            ],
            "customInstructions": {
                connector: note
                for connector, note in connector_instructions.saved(context.database).items()
                if not isinstance(provider, str) or connector == provider
            },
            "meaning": "Capability documentation does not grant permission "
            "or prove installation. "
            "Current grants, resource access and installed health govern observation.",
        }
    )


async def _open_items(
    agent: Agent, accounts: Accounts, tool: str, args: JsonObject, context: ToolContext
) -> str:
    return await open_items_control.invoke(agent, accounts, args, context)


async def _card_join(
    agent: Agent, accounts: Accounts, tool: str, args: JsonObject, context: ToolContext
) -> str:
    return item_cards.join(agent, args, context)


async def _card_let_go(
    agent: Agent, accounts: Accounts, tool: str, args: JsonObject, context: ToolContext
) -> str:
    return await item_cards.let_go_replaced(agent, accounts, str(args["card"]), context)


async def _start_wake_up(
    agent: Agent, accounts: Accounts, tool: str, args: JsonObject, context: ToolContext
) -> str:
    return round_wake_ups.start(agent, args, context)


CONTROLS: dict[str, Control] = {
    "GetConnectorStatus": _connector_status,
    "UpdateOpenItems": _open_items,
    MANAGE_PLAYBOOK: playbooks.control,
    "card_join": _card_join,
    "card_let_go": _card_let_go,
    "StartWakeUp": _start_wake_up,
    "rolodex_undone": rolodex_undone.control,
    **{name: brief_chat.invoke for name in brief_chat.CONTROLS},
}
