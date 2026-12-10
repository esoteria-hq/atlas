"""Fast-path routing rules for lightweight side calls (chat titles and live status lines)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.config import Effort

if TYPE_CHECKING:
    from atlas.harness.openai_transport import ModelRequest

FAST_SIDE_SCOPES: frozenset[str] = frozenset({"title", "status_line"})
CLAUDE_FAST_MODEL = "haiku"


def is_fast_side_call(request: ModelRequest) -> bool:
    """Whether `request` is a short, latency-sensitive side call that should prefer a fast model
    and warm worker."""
    return request.cache_scope in FAST_SIDE_SCOPES


def claude_side_model(request: ModelRequest, chosen_model: str | None) -> str | None:
    """The model a Claude subscription side call runs on: Haiku for lightweight side calls, else
    the user's chosen model."""
    return CLAUDE_FAST_MODEL if is_fast_side_call(request) else chosen_model


def reasoning_headroom(effort: Effort, default_headroom: int) -> int:
    """Reasoning token headroom added to `max_output_tokens`: zero when reasoning is off."""
    return 0 if effort == "none" else default_headroom
