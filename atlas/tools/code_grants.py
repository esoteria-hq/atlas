"""Session-scoped allow-grant helpers for Atlas Code tools (device-free leaf)."""

from __future__ import annotations

from collections.abc import Sequence

from atlas.code_shell_policy import classify_shell_command
from atlas.store import code_sessions
from atlas.store.code_sessions import CodeGrantScope
from atlas.tools.arguments import flag, text
from atlas.tools.tool_context import JsonObject, ToolContext


def has_code_session_grant(
    context: ToolContext,
    scope: CodeGrantScope,
    pattern: str,
) -> bool:
    """Whether `context.session_id` holds a session-scoped grant for `(scope, pattern)`."""
    if not pattern.strip():
        return False
    return code_sessions.has_session_allow(context.database, context.session_id, scope, pattern)


def shell_grant_key(commands: Sequence[str]) -> str:
    """Primary executable name when all pipeline segments share one command, else `""`."""
    cleaned = [cmd.strip() for cmd in commands if cmd.strip()]
    if not cleaned or len(set(cleaned)) != 1:
        return ""
    return cleaned[0]


def code_call_has_session_grant(name: str, parsed: JsonObject, context: ToolContext) -> bool:
    """Whether an `ask`-mode Atlas Code call is covered by a session-scoped allow grant."""
    if name == "CodeShell":
        if flag(parsed, "unsandboxed"):
            return False
        if has_code_session_grant(context, "tool", "CodeShell"):
            return True
        command = text(parsed, "command")
        if command is None:
            return False
        classification = classify_shell_command(command)
        if classification.safety == "forbidden":
            return False
        cmd_key = shell_grant_key(classification.commands)
        return bool(cmd_key) and has_code_session_grant(context, "shell_cmd", cmd_key)
    return has_code_session_grant(context, "tool", name)
