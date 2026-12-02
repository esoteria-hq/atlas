"""The one gate the action decision applies the user's permission levels through before a call
runs (`permission_gate.apply_level`, which installs itself as the tools register, so nothing the
registry imports reaches the user's connections), and what the level it found means for the call
(`needs_approval`, `waits_on_its_card`), which every step and tool reads here. With no gate
installed, every call is refused rather than run as though the user had set no levels."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # The tools read the level here before the registry loads, which imports the context.
    from atlas.tools.tool_context import JsonObject, ToolContext
    from atlas.tools.tool_outcome import ToolOutcome

# The call's context carrying its level and the account it is bound to; an ordinary tool result
# when its account can't be selected (`ToolOutcome`); or why the user switched the action off.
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
    return context.permission_level == "needs_approval"


def waits_on_its_card(context: ToolContext) -> bool:
    """Whether this call's card must wait for the user: its action is on Needs approval, or the
    scope check holds it (a website input pressing a send, `action_context`). A tool asks this
    before it runs a change directly instead of proposing its card."""
    return context.review_required
