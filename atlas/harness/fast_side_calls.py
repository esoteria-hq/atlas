"""Fast-path routing rules for lightweight side calls (chat titles and live status lines)."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Literal

from atlas.config import Effort
from atlas.store import model_keys

if TYPE_CHECKING:
    from atlas.harness.openai_transport import ModelRequest

FAST_SIDE_SCOPES: frozenset[str] = frozenset({"title", "status_line", "page_excerpt"})
WARM_SIDE_SCOPES: frozenset[str] = frozenset(
    {"title", "status_line", "auto_review", "vision", "page_excerpt"}
)
CLAUDE_FAST_MODEL = "haiku"
type Slot = Literal["primary", "background", "subagent", "side"]


def is_fast_side_call(request: ModelRequest) -> bool:
    """Whether `request` is a short, latency-sensitive side call that should prefer a fast model
    and warm worker."""
    return request.cache_scope in FAST_SIDE_SCOPES


def uses_warm_side_worker(request: ModelRequest) -> bool:
    """Whether a subscription side call should reuse a warm CLI worker from `SideCallPool`
    (titles, status lines, Auto Review, and vision)."""
    return request.cache_scope in WARM_SIDE_SCOPES


def uses_warm_codex(request: ModelRequest) -> bool:
    """Alias for `uses_warm_side_worker` for Codex subscription side calls."""
    return uses_warm_side_worker(request)


def own_slot(*, subagent: bool, background: bool, side_slot: bool) -> Slot:
    """OwnModel slot for a transport: subagent, background, side-call, or primary."""
    if subagent:
        return "subagent"
    if background:
        return "background"
    return "side" if side_slot else "primary"


def uses_background_for_side_call(
    request: ModelRequest, database: sqlite3.Connection | None, side_pool: object | None
) -> bool:
    """Whether a subscription side call should bypass the CLI and use a saved background HTTP
    key."""
    return (
        side_pool is not None
        and database is not None
        and is_fast_side_call(request)
        and model_keys.has_working_background(database)
    )


def claude_side_model(request: ModelRequest, chosen_model: str | None) -> str | None:
    """The model a Claude subscription side call runs on: Haiku for lightweight side calls, else
    the user's chosen model."""
    return CLAUDE_FAST_MODEL if is_fast_side_call(request) else chosen_model


def reasoning_headroom(effort: Effort, default_headroom: int) -> int:
    """Reasoning token headroom added to `max_output_tokens`: zero when reasoning is off."""
    return 0 if effort == "none" else default_headroom
