"""Subscription fallback waterfall: routes turns and side calls across connected $0 subscriptions
(primary -> backup) on usage limits, auto-returns to primary at `resets_at`, and gates paid API key
fallback behind explicit user approval."""

import sqlite3
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from atlas import config
from atlas.config_supplies import at_plan_limit
from atlas.harness import (
    claude_subscription,
    codex_subscription,
    gemini_usage,
    plan_limit,
    subscription_choice,
)
from atlas.harness.code_advisor_pairing import model_family
from atlas.harness.events import MessageComplete, RunEvent, SubscriptionFallback
from atlas.harness.model_errors import ModelError, PlanLimitFailover, PlanLimitHit
from atlas.harness.who_answers import PLAN_LABEL, Answering, noted
from atlas.store import code_sessions, model_holds, model_keys, tasks
from atlas.store import sessions as stored_sessions
from atlas.store import subscription_waterfall as store
from atlas.store.model_keys import SubscriptionName
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.usage import Usage

type CapabilityPlanName = SubscriptionName | Literal["gemini"]
type CapabilityRole = Literal["primary", "backup", "program"]

_FAMILY_ENV_KEY: dict[str, str] = {
    "claude": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "kimi": "MOONSHOT_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
}
_EXTERNAL_HARNESS: dict[CapabilityPlanName, str] = {
    "claude": "claude_code",
    "chatgpt": "codex",
    "gemini": "antigravity",
}


@dataclass(frozen=True)
class SubscriptionCapability:
    """One connected or locally available $0 subscription plan and its Atlas Code capabilities."""

    name: CapabilityPlanName
    connected: bool
    role: CapabilityRole | None
    cli_available: bool
    native_harness: bool
    external_harness: str
    cooling_down: bool
    resets_at: float | None
    active_fallback: SubscriptionName | None = None


if TYPE_CHECKING:
    from atlas.harness.loop import RunContext
    from atlas.harness.openai_transport import ModelReply, ModelRequest
    from atlas.harness.side_workers import SideCallPool


@dataclass(frozen=True)
class ActiveFallback:
    """The primary subscription is cooling down and the backup $0 subscription is serving."""

    primary: SubscriptionName
    active: SubscriptionName
    resets_at: float | None


def connected_subscriptions(database: sqlite3.Connection | None) -> tuple[SubscriptionName, ...]:
    """Connected $0 subscriptions in priority order: primary first, optional backup second."""
    primary = subscription_choice.chosen(database)
    if primary is None:
        return ()
    if database is None:
        return (primary,)
    backup = store.backup(database)
    if backup is not None and backup.name != primary:
        return (primary, backup.name)
    return (primary,)


def _answers_for(
    name: SubscriptionName, connected: tuple[SubscriptionName, ...]
) -> tuple[SubscriptionName, ...]:
    """The plans that may answer what `name` is asked, in order: `name`, then the others where the
    user has Atlas switch when a plan is used up (`config_supplies.at_plan_limit`)."""
    if at_plan_limit() != "switch":
        return (name,)
    return tuple(sorted(connected, key=lambda each: each != name))


def _in_order(database: sqlite3.Connection | None) -> tuple[SubscriptionName, ...]:
    """The plans that may answer a call that names none itself, in order."""
    connected = connected_subscriptions(database)
    return _answers_for(_asked_first(database, connected), connected) if connected else ()


def _asked_first(
    database: sqlite3.Connection | None, connected: tuple[SubscriptionName, ...]
) -> SubscriptionName:
    """The user's primary plan. Where Atlas may not switch by itself, a chat the user moved to
    another plan takes its Subagents and side calls along, so none waits on the plan it left."""
    task_id = stored_sessions.model_task_context.get()
    if database is None or task_id is None or at_plan_limit() == "switch":
        return connected[0]
    task = tasks.find(database, task_id)
    chat = tasks.root(database, task).session_id if task is not None else ""
    found = stored_sessions.find_session(database, chat)
    picked = found.model_override if found is not None else None
    if not picked and chat:
        bound = code_sessions.get(database, chat)
        picked = bound.model_override if bound is not None else None
    plan = subscription_choice.plan_of(picked) if picked else None
    return plan if plan is not None and plan in connected else connected[0]


def _future_reset(resets_at: float | None, now: float) -> float | None:
    if resets_at is None:
        return None
    normalized = resets_at / 1000.0 if resets_at > 10_000_000_000 else resets_at
    return normalized if normalized > now else None


def _has_env_key_for(model_id: str) -> bool:
    env_key = _FAMILY_ENV_KEY.get(model_family(model_id))
    return bool(env_key and (config.secret(env_key) or "").strip())


def subscription_capabilities(
    database: sqlite3.Connection | None, *, now: float
) -> tuple[SubscriptionCapability, ...]:
    """Connected subscriptions (`claude`, `chatgpt`) plus local Antigravity (`gemini`) capability,
    quota cooldown, and failover metadata for Atlas Code."""
    connected = connected_subscriptions(database)
    cooldowns = store.active_cooldowns(database, now=now) if database is not None else {}
    fallback = active_fallback(database, now=now)
    items: list[SubscriptionCapability] = []
    for index, name in enumerate(connected):
        role: CapabilityRole = "primary" if index == 0 else "backup"
        cli_ok = (
            claude_subscription.users_claude() is not None
            if name == "claude"
            else codex_subscription.users_codex() is not None
        )
        cooldown = cooldowns.get(name)
        items.append(
            SubscriptionCapability(
                name=name,
                connected=True,
                role=role,
                cli_available=cli_ok,
                native_harness=True,
                external_harness=_EXTERNAL_HARNESS[name],
                cooling_down=cooldown is not None,
                resets_at=cooldown.effective_reset() if cooldown is not None else None,
                active_fallback=(
                    fallback.active if fallback is not None and fallback.primary == name else None
                ),
            )
        )
    if gemini_usage.installed():
        items.append(
            SubscriptionCapability(
                name="gemini",
                connected=True,
                role="program",
                cli_available=True,
                native_harness=False,
                external_harness=_EXTERNAL_HARNESS["gemini"],
                cooling_down=False,
                resets_at=None,
                active_fallback=None,
            )
        )
    return tuple(items)


def ordered_subscriptions(
    database: sqlite3.Connection | None, *, now: float
) -> tuple[SubscriptionName, ...]:
    """Non-cooling-down connected $0 subscriptions in priority order."""
    connected = _in_order(database)
    if not connected or database is None:
        return connected
    cooldowns = store.active_cooldowns(database, now=now)
    return tuple(name for name in connected if name not in cooldowns)


def active_fallback(database: sqlite3.Connection | None, *, now: float) -> ActiveFallback | None:
    """Active $0 failover state when primary is cooling down and backup is ready to serve."""
    connected = _in_order(database)
    if len(connected) < 2 or database is None:
        return None
    primary, backup = connected[0], connected[1]
    cooldowns = store.active_cooldowns(database, now=now)
    if primary in cooldowns and backup not in cooldowns:
        return ActiveFallback(primary, backup, cooldowns[primary].resets_at)
    return None


def earliest_reset(database: sqlite3.Connection | None, *, now: float) -> float | None:
    """Earliest effective reset time among active cooldowns of connected subscriptions."""
    connected = _in_order(database)
    if not connected or database is None:
        return None
    cooldowns = store.active_cooldowns(database, now=now)
    resets = [cooldowns[name].effective_reset() for name in connected if name in cooldowns]
    return min(resets) if resets else None


def all_limited(database: sqlite3.Connection | None, *, now: float) -> bool:
    """Whether at least one subscription is connected and every connected one is cooling down."""
    connected = _in_order(database)
    if not connected or database is None:
        return False
    return not ordered_subscriptions(database, now=now)


def _paid_fallback_active(database: sqlite3.Connection | None, *, now: float) -> bool:
    """Whether all connected $0 subscriptions are limited AND the user explicitly approved using
    their saved paid API key until reset."""
    if database is None or not all_limited(database, now=now):
        return False
    if store.active_paid_fallback(database, now=now) is None:
        return False
    own = model_keys.saved(database)
    return own is not None and own.refused_at is None


def _all_limited_words(
    database: sqlite3.Connection | None,
    connected: tuple[SubscriptionName, ...] | None = None,
) -> str:
    """Plain words when every connected $0 subscription is at its usage limit."""
    active = connected if connected is not None else _in_order(database)
    if len(active) >= 2:
        return (
            "Both your Claude and ChatGPT subscriptions have reached their usage limits for now."
            " Send this again once one resets, or choose another option in Settings › Language."
        )
    if active == ("chatgpt",):
        return (
            "Your ChatGPT plan has reached its Codex usage limit for now."
            " Send this again once it resets."
        )
    return "Your Claude plan has reached its usage limit for now. Send this again once it resets."


def _effective_override(run: "RunContext") -> str | None:
    if run.model_override and run.model_override.strip():
        return run.model_override.strip()
    bound = code_sessions.get(run.connection, run.session_id)
    if bound is not None and bound.model_override and bound.model_override.strip():
        return bound.model_override.strip()
    return None


def turns(
    run: "RunContext",
    offered: frozenset[str],
    request: Callable[[], "ModelRequest"],
) -> AsyncGenerator[RunEvent] | None:
    """Run a turn on the subscription waterfall, or return None when the turn should go through
    the API-key loop (no subscription chosen, an explicit per-chat override targeting the saved
    API key, or all subscriptions limited with explicit paid-key fallback approval)."""
    now = run.now()
    connected = connected_subscriptions(run.connection)
    if not connected:
        return None
    override = _effective_override(run) if not run.tool_context.run.subagent else None
    if override:
        target = subscription_choice.plan_of(override)
        if target is not None and target in connected:
            return _waterfall_turns(run, offered, request, _answers_for(target, connected))
        own = model_keys.saved(run.connection)
        if (own is not None and own.refused_at is None) or _has_env_key_for(override):
            return None
    if _paid_fallback_active(run.connection, now=now):
        return None
    return _waterfall_turns(run, offered, request, _in_order(run.connection))


async def _waterfall_turns(
    run: "RunContext",
    offered: frozenset[str],
    request: Callable[[], "ModelRequest"],
    connected: tuple[SubscriptionName, ...],
) -> AsyncGenerator[RunEvent]:
    now = run.now()
    cooldowns = store.active_cooldowns(run.connection, now=now)
    candidates: tuple[SubscriptionName, ...] = tuple(
        name for name in connected if name not in cooldowns
    )
    if not candidates:
        first = min(connected, key=lambda name: cooldowns[name].effective_reset())
        resets_at = cooldowns[first].effective_reset()
        # What the user reads is when the plan said, never Atlas's own guess at it.
        met = PlanLimit(
            label(first), _all_limited_words(run.connection, connected), cooldowns[first].resets_at
        )
        words = _all_limited_words(run.connection, connected)
        model_holds.noted(
            run.connection,
            words,
            cause="subscription plan limit",
            now=now,
            raises=True,
            kind="plan_limit",
            resets_at=resets_at,
        )
        if waiting := plan_limit.waits(run, Usage(), met):
            yield waiting
            return
        yield MessageComplete("error", "", words, usage=Usage(), reason="model_busy")
        return

    total = Usage()
    primary = connected[0]
    if candidates[0] != primary:
        cooldown = store.active_cooldown(run.connection, primary, now=now)
        yield SubscriptionFallback(
            primary=primary,
            active=candidates[0],
            resets_at=cooldown.resets_at if cooldown is not None else None,
        )

    for index, name in enumerate(candidates):
        has_next = index + 1 < len(candidates)
        step_now = run.now()
        runner = (
            claude_subscription.turns(run, offered, request, allow_failover=has_next)
            if name == "claude"
            else codex_subscription.turns(run, offered, request, allow_failover=has_next)
        )
        asked = candidates[index - 1] if index else primary
        by = Answering(label(name), step_now, instead_of=label(asked) if asked != name else None)
        noting = noted(runner, run.connection, run.tool_context.run_state.task, by)
        try:
            async with aclosing(noting) as events:
                async for event in events:
                    if isinstance(event, MessageComplete) and total != Usage():
                        yield MessageComplete(
                            event.status,
                            event.text,
                            event.error,
                            usage=total + event.usage,
                            instruction_revision=event.instruction_revision,
                            retry_after=event.retry_after,
                            restarting=event.restarting,
                            parked=event.parked,
                            held=event.held,
                            checked_in=event.checked_in,
                            stalled=event.stalled,
                            before_steps=event.before_steps,
                            told=event.told,
                            reason=event.reason,
                            model_held=event.model_held,
                            to_type=event.to_type,
                        )
                    else:
                        yield event
        except PlanLimitFailover as limited:
            if isinstance(limited.usage, Usage):
                total += limited.usage
            next_sub = candidates[index + 1]
            safe_reset = _future_reset(limited.resets_at, run.now())
            yield SubscriptionFallback(primary=name, active=next_sub, resets_at=safe_reset)
        else:
            return


async def side_reply(
    request: "ModelRequest",
    body_for: Callable[["ModelRequest"], dict[str, Any]],
    database: sqlite3.Connection | None,
    *,
    now: float,
    side_pool: "SideCallPool | None",
) -> "ModelReply | None":
    """Answer a side call across the subscription waterfall. Returns None only when no subscription
    applies or explicit paid-key fallback is active; never silently falls through to a paid key."""
    connected = connected_subscriptions(database)
    if not connected or not subscription_choice.plan_answers(request, allows_picture=True):
        return None
    if _paid_fallback_active(database, now=now):
        return None
    candidates = ordered_subscriptions(database, now=now)
    if not candidates:
        raise ModelError(_all_limited_words(database), status=429)
    body = body_for(request)
    last_error: ModelError | None = None
    for index, name in enumerate(candidates):
        try:
            if name == "claude":
                reply = await claude_subscription.once(request, body, database, side_pool=side_pool)
            else:
                reply = await codex_subscription.once(request, body, database, side_pool=side_pool)
        except PlanLimitHit as limited:
            if database is not None:
                store.record_cooldown(
                    database,
                    name,
                    now=now,
                    resets_at=_future_reset(limited.resets_at, now),
                    reason="rate_limit",
                )
            last_error = limited
            if index + 1 < len(candidates):
                continue
            raise
        if database is not None:
            store.clear_cooldown(database, name)
        return reply
    assert last_error is not None
    raise last_error


def label(name: SubscriptionName) -> str:
    return PLAN_LABEL[name]
