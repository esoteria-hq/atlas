"""Foreground full-desktop session grant card (`screen_control.lease`) and active lease gating.

Only a chat request started by the user (`context.asked_by_the_user`, chat session/trigger) may
request foreground full-desktop control — never routines, Wake-ups, or Rounds — and the grant
never offers Always allow across sessions. Approving the card starts a time-bounded lease on the
device (`screen.lease_start`), which automatically suspends while any other approval card waits
and ends immediately on `screen.aborted` or task end."""

import json
import sqlite3
from collections.abc import Collection
from typing import Literal

from atlas.card_kinds import CardKind
from atlas.store import action_reviews, tasks
from atlas.store.approvals import JsonObject, create_card, find_card
from atlas.store.lifecycles import APPROVALS
from atlas.tools.action_decision.decision import Refused, WaitsOnCard
from atlas.tools.registry import ToolContext
from atlas.tools.services import ScreenLeaseInfo
from atlas.tools.toolsets import DRIVES_THE_USERS_SCREEN, USERS_SCREEN_CONTROL

SCREEN_CONTROL_CARD: CardKind = "screen_control.lease"
SCREEN_CONTROL_CONNECTOR = USERS_SCREEN_CONTROL
LEASE_TTL_SECONDS = 600

# Foreground screen-control tools gated behind an approved chat-only session lease.
SCREEN_CONTROL_TOOLS: frozenset[str] = DRIVES_THE_USERS_SCREEN

type InRequest = Literal["allowed", "not_allowed", "waiting"]

ASKED = "screen_lease"
CHAT_ONLY_REFUSAL = (
    "Full-screen control is only available in a chat you started, never in routines, Wake-ups, "
    "or Rounds."
)
DENIED_REFUSAL = (
    "The user didn't allow Atlas to control their screen for this task. Don't retry it; use "
    "background app tools or ask what they'd like."
)
ABORTED_REFUSAL = (
    "Full-screen control was stopped ({reason}). Don't resume screen control automatically; "
    "report where you stopped and ask the user how they'd like to continue."
)
_ASKING = (
    "Nothing was done on the screen yet: the user is asked on a card in their chat whether Atlas "
    "may control their screen for this task. Your run ends here; you're woken with their answer, "
    "and on Allow you make this exact call again."
)
_STILL_WAITING = (
    "The user hasn't answered whether Atlas may control their screen for this task yet, so "
    "nothing was done. End your run now; you're woken with their answer."
)


def shortcut_for(platform: object) -> str:
    """The global instant-abort chord shown to the user for `platform`."""
    return "Cmd+Shift+Escape" if str(platform) == "macos" else "Ctrl+Shift+Escape"


def title() -> str:
    """The session grant card's question."""
    return "Let Atlas control your screen for this task?"


def summary(platform: object = "macos") -> str:
    """The line under the title naming cursor/focus takeover and the abort shortcut."""
    return (
        "Atlas will take your cursor and focus on your active display. "
        f"Press {shortcut_for(platform)} or move the mouse to stop immediately."
    )


def is_chat_request(context: ToolContext) -> bool:
    """Whether `context` is a user-initiated chat request (never a routine, Wake-up, or Round)."""
    if not context.asked_by_the_user:
        return False
    run = context.run
    return run.in_chat and run.root_kind.users_chat and run.root_trigger == "chat"


def in_request(database: sqlite3.Connection, task_ids: Collection[str]) -> InRequest | None:
    """The latest `screen_control.lease` card raised by `task_ids`, if any."""
    if not task_ids:
        return None
    row = database.execute(
        "SELECT a.status, a.decided_by FROM approvals a JOIN action_reviews r ON r.card_id=a.id"
        f" WHERE r.task_id IN ({','.join('?' * len(task_ids))}) AND a.kind=?"
        " ORDER BY a.created_at DESC, a.rowid DESC LIMIT 1",
        (*task_ids, SCREEN_CONTROL_CARD),
    ).fetchone()
    if row is None:
        return None
    status, decided_by = row
    if status in APPROVALS.group("in_play"):
        return "waiting"
    if status == "sent":
        return "allowed"
    return "not_allowed" if status == "dismissed" and decided_by is not None else None


def active_lease(context: ToolContext) -> ScreenLeaseInfo | None:
    """The active foreground screen lease for `context`'s root task, if any."""
    if context.task is None or context.devices is None:
        return None
    root = tasks.root(context.database, context.task)
    return context.devices.screen_leases.active_for_task(root.id)


def ensure_lease(
    name: str, parsed: JsonObject, context: ToolContext
) -> WaitsOnCard | Refused | None:
    """Ensure `context`'s root task holds an active approved foreground screen lease.

    Returns None when the task already holds a live lease and the call may proceed; otherwise
    returns a refusal (non-chat run, aborted lease, denied card, unreachable device) or a
    `WaitsOnCard` holding the `screen_control.lease` card."""
    if not is_chat_request(context):
        return Refused.because(CHAT_ONLY_REFUSAL, category="denied")
    task = context.task
    if task is None or context.devices is None:
        return Refused.because("Full-screen control requires an active chat task and device.")
    database = context.database
    root = tasks.root(database, task)
    leases = context.devices.screen_leases
    if reason := leases.aborted_reason(root.id):
        return Refused.because(ABORTED_REFUSAL.format(reason=reason), category="denied")
    if leases.active_for_task(root.id) is not None:
        return None
    request = [each.id for each in tasks.with_subagents(database, root.id)]
    said = in_request(database, request)
    if said == "not_allowed":
        return Refused.because(DENIED_REFUSAL, category="denied")
    if said == "waiting":
        waiting = json.dumps({ASKED: "waiting", "message": _STILL_WAITING})
        return WaitsOnCard(waiting, None, ends_run=True, takes_heading=False)
    on_line = context.devices.switched_on(SCREEN_CONTROL_CONNECTOR)
    if not on_line:
        return Refused.because(
            context.devices.unreachable(SCREEN_CONTROL_CONNECTOR), category="switched_off"
        )
    device = on_line[0]
    shortcut = shortcut_for(device.platform)
    card = create_card(
        database,
        session_id=root.session_id,
        tool_call_id=context.tool_call_id,
        connection_id=device.device_id,
        account=device.name,
        kind=SCREEN_CONTROL_CARD,
        payload={
            "tool": name,
            "arguments": parsed,
            "device_id": device.device_id,
            "device_name": device.name,
            "platform": device.platform,
            "shortcut": shortcut,
            "task_id": root.id,
        },
        summary=summary(device.platform),
        now=context.clock().timestamp(),
    )
    action_reviews.bind(database, card.id, task)
    output = json.dumps(
        {"approval_id": card.id, ASKED: "asked", "message": _ASKING}, ensure_ascii=False
    )
    return WaitsOnCard(output, card.id, ends_run=True, takes_heading=False)


def asked(name: str, parsed: JsonObject, context: ToolContext) -> WaitsOnCard | Refused | None:
    """Dispatch gate (`action_decision.before_a_call`): gates foreground screen tools behind a
    session lease card, and refuses stale observation_ids before Auto Review or cards run."""
    if name not in SCREEN_CONTROL_TOOLS:
        return None
    gated = ensure_lease(name, parsed, context)
    if gated is not None:
        return gated
    if name == "LookAtComputerScreen" or context.run.decided_card:
        return None
    if context.task is None or context.devices is None:
        return None
    root = tasks.root(context.database, context.task)
    lease = context.devices.screen_leases.active_for_task(root.id)
    if lease is None:
        return None
    obs_id = str(parsed.get("observation_id") or "")
    if not obs_id or not context.devices.screen_leases.is_observation_fresh(
        root.id, lease.lease_id, obs_id
    ):
        return Refused.because(
            "That observation_id is missing or stale. Call LookAtComputerScreen first to get a "
            "fresh observation_id before acting on the screen.",
            category="stale_observation",
        )
    return None


def not_allowed(database: sqlite3.Connection, card_id: str) -> str | None:
    """What the run hears of the user's Don't allow on a `screen_control.lease` card."""
    card = find_card(database, card_id)
    if card is None or card.kind != SCREEN_CONTROL_CARD:
        return None
    return DENIED_REFUSAL
