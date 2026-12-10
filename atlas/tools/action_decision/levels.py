"""The one gate the action decision applies the user's permission levels through before a call
runs."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atlas.tools.tool_context import JsonObject, ToolContext
    from atlas.tools.tool_outcome import ToolOutcome

type LevelGate = Callable[
    [str, JsonObject, ToolContext], Awaitable[ToolContext | ToolOutcome | str]
]
_gate: LevelGate | None = None


def gate_levels(gate: LevelGate) -> None:
    """Install the one gate the decision applies permission levels through."""
    global _gate
    _gate = gate


def installed() -> LevelGate | None:
    """The gate installed, or None before the tools register."""
    return _gate


def needs_approval(context: ToolContext) -> bool:
    """Whether the user set the call's action to Needs approval: its card waits for them, and
    nothing goes now."""
    return context.action.permission_level == "needs_approval"


def waits_on_its_card(context: ToolContext) -> bool:
    """Whether this call's card must wait for the user: its action is on Needs approval, or the
    scope check holds it (a website input pressing a send, `action_context`). A tool asks this
    before it runs a change directly instead of proposing its card."""
    return context.action.review_required
