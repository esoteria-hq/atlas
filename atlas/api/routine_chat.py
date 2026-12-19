"""Bind `UpdateRoutine` to every run that has it, the user's conversations and Atlas's own runs
alike (`routine_tool`), and chat's `ReadRoutineSource` to the user's own conversations."""

import sqlite3
from dataclasses import dataclass

from atlas.api import routine_sources, routine_tool
from atlas.api.contracts.routines import RoutineSourceParams
from atlas.api.live_sessions import LiveSessions
from atlas.api.routines import RunAccounts
from atlas.api.rpc_errors import RpcError
from atlas.harness.agent import Agent
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.routines import UPDATE_ROUTINE
from atlas.tools.services import DeviceLine


@dataclass
class ToolConnection:
    database: sqlite3.Connection
    agent: Agent
    accounts: RunAccounts
    # The user's Devices, so a Files selector is settled as their Mac names it.
    devices: DeviceLine | None = None
    sessions: LiveSessions | None = None
    immediate_broadcast: bool = True


async def invoke(
    agent: Agent,
    accounts: RunAccounts,
    name: str,
    args: JsonObject,
    context: ToolContext,
) -> str:
    """`UpdateRoutine` in any run; `ReadRoutineSource` only in the user's own conversations."""
    connection = ToolConnection(context.database, agent, accounts, context.services.devices)
    return await invoke_with_connection(connection, name, args, context)


async def invoke_with_connection(
    connection: ToolConnection,
    name: str,
    args: JsonObject,
    context: ToolContext,
) -> str:
    """`UpdateRoutine` / `ReadRoutineSource` using a prebuilt `ToolConnection`."""
    if context.run_state.task is None:
        return tool_error("Routines are set up and changed only from a run.")
    if name == UPDATE_ROUTINE:
        return await routine_tool.invoke(connection, args, context)
    if not routine_tool.the_users_own(context):
        return tool_error("Earlier work is read to repeat it only in the user's own chat.")
    try:
        result = await routine_sources.read(
            connection, context.session_id, RoutineSourceParams(**args)
        )
        return result.model_dump_json()
    except (ValueError, RpcError) as error:
        return tool_error(str(error))
