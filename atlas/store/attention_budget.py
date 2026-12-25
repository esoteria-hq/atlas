"""Deterministic attention budget and proactivity cooldown for unsolicited offers.

Enforces four immediate anti-annoyance gates on unsolicited offers (`unasked=1`, non-urgent):
1. Declined topics remain suppressed until explicitly reopened.
2. Working-hours gate fails closed when the user's timezone is unknown and falls back to
   `proactivity.rounds` hours when `writing_first.hours` is unset.
3. Unanswered offers past `unanswered_after_hours` and declined offers trigger a quiet cooldown
   (default 2 days; 7 days in strict mode).
4. Rolling 24-hour unsolicited offer ceiling (default 1 per 24 hours).

Urgent items and user-requested replies are never blocked by this gate."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Literal, Required, TypedDict, Unpack
from zoneinfo import ZoneInfo

from atlas import bringing, config
from atlas.config_proactivity import (
    Bringing,
    CooldownScope,
    Hours,
    ProactivitySettings,
    WritingFirst,
)
from atlas.store.attention_categories import (
    category_for_card as category_for_card,
)
from atlas.store.attention_categories import (
    normalize_category as normalize_category,
)
from atlas.store.attention_categories import (
    normalize_topic_key as normalize_topic_key,
)
from atlas.store.attention_categories import (
    topic_for_card as topic_for_card,
)
from atlas.store.db import transaction
from atlas.store.forgetting import Forgetting, Phase, Step

HOUR_SECONDS = 3600.0
DAY_SECONDS = 86400.0

type OfferOutcome = Literal["unanswered", "acted", "declined"]
type CooldownReason = Literal["unanswered_cooldown", "declined_cooldown"]
type BlockReason = (
    Literal[
        "topic_declined",
        "category_cooldown",
        "unknown_timezone",
        "outside_working_hours",
        "daily_ceiling",
    ]
    | CooldownReason
)
type DecisionReason = Literal["allowed", "urgent_bypass", "disabled"] | BlockReason


@dataclass(frozen=True)
class AttentionPolicy:
    """Pure policy configuration for unsolicited offer gating."""

    enabled: bool = True
    cooldown_scope: CooldownScope = "global"
    max_unsolicited_per_24h: int | None = 1
    unanswered_cooldown_days: int = 2
    declined_cooldown_days: int = 2
    unanswered_after_hours: float = 24.0
    respect_working_hours: bool = True
    working_hours: Hours | None = None
    fallback_start_hour: int = 8
    fallback_end_hour: int = 20


@dataclass(frozen=True)
class ThrottledCategory:
    """A category temporarily throttled after a declined or unanswered unsolicited offer."""

    category: str
    reason: CooldownReason
    until: float


@dataclass(frozen=True)
class AttentionDecision:
    """Outcome of checking whether an unsolicited offer may surface now."""

    allow: bool
    reason: DecisionReason
    next_allowed_at: float | None = None
    detail: str = ""


@dataclass(frozen=True)
class SuppressedTopic:
    """A declined topic suppressed from future unsolicited offers until reopened."""

    topic_key: str
    topic_label: str
    declined_at: float
    source_task_id: str | None = None


@dataclass(frozen=True)
class AttentionStatus:
    """Current snapshot of the attention budget for prompts, Coordinator, and CLI inspection."""

    enabled: bool
    timezone_known: bool
    in_working_hours: bool
    offers_last_24h: int
    max_unsolicited_per_24h: int | None
    cooldown_reason: CooldownReason | None
    cooldown_until: float | None
    next_allowed_at: float | None
    can_offer_now: bool
    block_reason: BlockReason | None
    suppressed_topics: tuple[SuppressedTopic, ...]
    throttled_categories: tuple[ThrottledCategory, ...] = ()
    cooldown_scope: CooldownScope = "global"


def policy_from_settings(
    proactivity: ProactivitySettings,
    writing_first: WritingFirst,
    *,
    strict_override: bool | None = None,
    bringing_level: Bringing = "balanced",
) -> AttentionPolicy:
    """Build an `AttentionPolicy` from validated `config.yaml` settings."""
    settings = proactivity.attention
    rounds, r_set = proactivity.rounds, proactivity.rounds.model_fields_set
    strict = settings.strict if strict_override is None else strict_override
    ceiling_set = "max_unsolicited_per_24h" in settings.model_fields_set
    scope_set = "cooldown_scope" in settings.model_fields_set
    unanswered_set = "unanswered_cooldown_days" in settings.model_fields_set
    declined_set = "declined_cooldown_days" in settings.model_fields_set
    max_24h = settings.max_unsolicited_per_24h if (strict or ceiling_set) else None
    scope: CooldownScope = (
        settings.cooldown_scope if scope_set else ("global" if strict else "category")
    )
    unset = 7 if strict else (0 if bringing_level == "eager" else None)
    return AttentionPolicy(
        enabled=settings.enabled,
        cooldown_scope=scope,
        max_unsolicited_per_24h=max_24h,
        unanswered_cooldown_days=(
            settings.unanswered_cooldown_days if unanswered_set or unset is None else unset
        ),
        declined_cooldown_days=(
            settings.declined_cooldown_days if declined_set or unset is None else unset
        ),
        unanswered_after_hours=settings.unanswered_after_hours,
        respect_working_hours=settings.respect_working_hours if strict else False,
        working_hours=writing_first.hours,
        fallback_start_hour=rounds.day_start_hour if "day_start_hour" in r_set else 8,
        fallback_end_hour=rounds.day_end_hour if "day_end_hour" in r_set else 20,
    )


def policy_from_config(*, strict_override: bool | None = None) -> AttentionPolicy:
    """Read the profile's current `AttentionPolicy` from `config.yaml`."""
    return policy_from_settings(
        config.proactivity_settings(),
        config.writing_first(),
        strict_override=strict_override,
        bringing_level=bringing.level(),
    )


class _CheckOfferOptions(TypedDict, total=False):
    topic_key: Required[str | None]
    now: Required[float]
    zone: Required[ZoneInfo | None]
    policy: Required[AttentionPolicy]
    category: str | None
    urgent: bool


def _working_hours_block(
    now: float, zone: ZoneInfo | None, policy: AttentionPolicy
) -> AttentionDecision | None:
    if not policy.respect_working_hours:
        return None
    if zone is None:
        return AttentionDecision(
            allow=False,
            reason="unknown_timezone",
            next_allowed_at=None,
            detail="User timezone is not configured; failing closed for unsolicited offers.",
        )
    in_hours, next_open = _working_hours_window(now, zone, policy)
    if not in_hours:
        return AttentionDecision(
            allow=False,
            reason="outside_working_hours",
            next_allowed_at=next_open,
            detail="Outside the user's allowed working hours.",
        )
    return None


def _cooldown_block(
    database: sqlite3.Connection,
    *,
    category: str,
    now: float,
    policy: AttentionPolicy,
) -> AttentionDecision | None:
    if policy.cooldown_scope == "category":
        if not category:
            return None
        throttled = _category_cooldown(database, category=category, now=now, policy=policy)
        if throttled is None:
            return None
        return AttentionDecision(
            allow=False,
            reason="category_cooldown",
            next_allowed_at=throttled.until,
            detail=f"Category {category!r} is throttled after a {throttled.reason}.",
        )
    cooldown = _active_cooldown(database, now=now, policy=policy)
    if cooldown is None:
        return None
    reason, until = cooldown
    return AttentionDecision(
        allow=False,
        reason=reason,
        next_allowed_at=until,
        detail=(
            "Quiet cooldown active after an ignored unsolicited offer."
            if reason == "unanswered_cooldown"
            else "Quiet cooldown active after a declined unsolicited offer."
        ),
    )


def _daily_ceiling_block(
    database: sqlite3.Connection, *, now: float, policy: AttentionPolicy
) -> AttentionDecision | None:
    if policy.max_unsolicited_per_24h is None:
        return None
    recent = _offers_in_last_24h(database, now=now)
    if len(recent) < policy.max_unsolicited_per_24h:
        return None
    next_at = (
        None
        if policy.max_unsolicited_per_24h == 0
        else recent[policy.max_unsolicited_per_24h - 1] + DAY_SECONDS
    )
    return AttentionDecision(
        allow=False,
        reason="daily_ceiling",
        next_allowed_at=next_at,
        detail=(f"Rolling 24h ceiling reached ({len(recent)}/{policy.max_unsolicited_per_24h})."),
    )


def check_offer(
    database: sqlite3.Connection,
    **options: Unpack[_CheckOfferOptions],
) -> AttentionDecision:
    """Evaluate all unsolicited-offer rules in strict order without reading the wall clock."""
    topic_key = options["topic_key"]
    now = options["now"]
    zone = options["zone"]
    policy = options["policy"]
    category = normalize_category(options.get("category"))
    urgent = options.get("urgent", False)
    if not policy.enabled:
        return AttentionDecision(allow=True, reason="disabled")
    if urgent:
        return AttentionDecision(allow=True, reason="urgent_bypass")

    normalized = normalize_topic_key(topic_key) if topic_key else ""
    if normalized and _suppressed_topic(database, normalized) is not None:
        return AttentionDecision(
            allow=False,
            reason="topic_declined",
            next_allowed_at=None,
            detail=f"Topic {normalized!r} was declined by the user.",
        )

    blocked = (
        _working_hours_block(now, zone, policy)
        or _cooldown_block(database, category=category, now=now, policy=policy)
        or _daily_ceiling_block(database, now=now, policy=policy)
    )
    if blocked is not None:
        return blocked
    return AttentionDecision(allow=True, reason="allowed")


class _RecordOfferOptions(TypedDict, total=False):
    topic_key: Required[str]
    now: Required[float]
    topic_label: str
    category: str


def record_offer(
    database: sqlite3.Connection,
    task_id: str,
    **options: Unpack[_RecordOfferOptions],
) -> bool:
    """Record a surfaced unsolicited offer (idempotent per `task_id`). Returns True if inserted."""
    topic_key = options["topic_key"]
    now = options["now"]
    topic_label = options.get("topic_label", "")
    category = options.get("category", "")
    normalized = normalize_topic_key(topic_key) or f"task:{task_id}"
    resolved_category = normalize_category(category) or category_for_card(database, task_id)
    with transaction(database):
        changed = database.execute(
            "INSERT OR IGNORE INTO attention_offers"
            "(id, task_id, topic_key, topic_label, category, offered_at, outcome) "
            "VALUES(?, ?, ?, ?, ?, ?, 'unanswered')",
            (uuid.uuid4().hex, task_id, normalized, topic_label.strip(), resolved_category, now),
        ).rowcount
    return changed > 0


def mark_acted(database: sqlite3.Connection, task_id: str, *, now: float) -> bool:
    """Mark a surfaced unsolicited offer as acted on so it does not trigger an unanswered
    cooldown."""
    with transaction(database):
        changed = database.execute(
            "UPDATE attention_offers SET outcome='acted', resolved_at=? "
            "WHERE task_id=? AND outcome='unanswered'",
            (now, task_id),
        ).rowcount
    return changed > 0


class _MarkDeclinedOptions(TypedDict, total=False):
    now: Required[float]
    suppress_topic: bool
    start_cooldown: bool
    topic_key: str | None
    topic_label: str | None
    category: str | None
    reason: str


def mark_declined(
    database: sqlite3.Connection,
    task_id: str,
    **options: Unpack[_MarkDeclinedOptions],
) -> None:
    """Mark an unsolicited offer declined and optionally suppress its topic until reopened."""
    now = options["now"]
    suppress_topic = options.get("suppress_topic", True)
    start_cooldown = options.get("start_cooldown", True)
    cooldown_cleared_at = None if start_cooldown else now
    topic_key = options.get("topic_key")
    topic_label = options.get("topic_label")
    category = normalize_category(options.get("category"))
    reason = options.get("reason", "")
    with transaction(database):
        existing = database.execute(
            "SELECT topic_key, topic_label, category FROM attention_offers WHERE task_id=?",
            (task_id,),
        ).fetchone()
        if existing is not None:
            resolved_key = normalize_topic_key(topic_key) if topic_key else str(existing[0])
            resolved_label = (
                topic_label.strip() if topic_label is not None else str(existing[1] or "")
            )
            resolved_category = (
                category
                or normalize_category(str(existing[2] or ""))
                or category_for_card(database, task_id)
            )
            database.execute(
                "UPDATE attention_offers "
                "SET outcome='declined', resolved_at=?, reason=?, category=?, "
                "cooldown_cleared_at=? WHERE task_id=?",
                (now, reason, resolved_category, cooldown_cleared_at, task_id),
            )
        else:
            if topic_key and topic_label is not None:
                resolved_key = normalize_topic_key(topic_key)
                resolved_label = topic_label.strip()
            else:
                derived_key, derived_label = topic_for_card(database, task_id)
                resolved_key = normalize_topic_key(topic_key) if topic_key else derived_key
                resolved_label = topic_label.strip() if topic_label is not None else derived_label
            resolved_category = category or category_for_card(database, task_id)
            database.execute(
                "INSERT INTO attention_offers"
                "(id, task_id, topic_key, topic_label, category, offered_at, outcome, "
                "resolved_at, reason, cooldown_cleared_at) VALUES(?, ?, ?, ?, ?, ?, 'declined', "
                "?, ?, ?)",
                (
                    uuid.uuid4().hex,
                    task_id,
                    resolved_key,
                    resolved_label,
                    resolved_category,
                    now,
                    now,
                    reason,
                    cooldown_cleared_at,
                ),
            )
        if suppress_topic and resolved_key:
            database.execute(
                "INSERT INTO attention_suppressed_topics"
                "(topic_key, topic_label, declined_at, source_task_id, reopened_at) "
                "VALUES(?, ?, ?, ?, NULL) "
                "ON CONFLICT(topic_key) DO UPDATE SET "
                "topic_label=CASE WHEN excluded.topic_label<>'' THEN excluded.topic_label "
                "ELSE attention_suppressed_topics.topic_label END, "
                "declined_at=excluded.declined_at, "
                "source_task_id=excluded.source_task_id, "
                "reopened_at=NULL",
                (resolved_key, resolved_label, now, task_id),
            )


def recall_offer(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """Undo a decline on `task_id` without reopening the card as pending (for example, when the
    user marks a dismissed card as already handled or wrong time)."""
    with transaction(database):
        database.execute(
            "UPDATE attention_offers SET outcome='acted', resolved_at=?, cooldown_cleared_at=? "
            "WHERE task_id=? AND outcome='declined'",
            (now, now, task_id),
        )
        database.execute(
            "UPDATE attention_suppressed_topics SET reopened_at=? "
            "WHERE source_task_id=? AND reopened_at IS NULL",
            (now, task_id),
        )


def reopen_offer(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """Return a declined offer to pending (`unanswered`) when its card is brought back or recalled,
    lifting its decline cooldown and topic suppression without falsely marking it acted."""
    with transaction(database):
        database.execute(
            "UPDATE attention_offers "
            "SET outcome='unanswered', resolved_at=NULL, reason='', cooldown_cleared_at=NULL "
            "WHERE task_id=? AND outcome='declined'",
            (task_id,),
        )
        database.execute(
            "UPDATE attention_suppressed_topics SET reopened_at=? "
            "WHERE source_task_id=? AND reopened_at IS NULL",
            (now, task_id),
        )


def record_approval_outcome(
    database: sqlite3.Connection,
    approval_card_id: str,
    *,
    outcome: Literal["acted", "declined", "recalled"],
    now: float,
    reason: str = "",
) -> None:
    """Mirror a user's decision on a reviewed approval card onto its owning unsolicited offer."""
    from atlas.store import action_reviews, execution_cards

    task = action_reviews.task_for(database, approval_card_id)
    if task is None:
        return
    owner = execution_cards.own_work_card(database, task.id)
    if owner is None:
        return
    if outcome == "acted":
        mark_acted(database, owner.task_id, now=now)
    elif outcome == "declined":
        mark_declined(database, owner.task_id, now=now, suppress_topic=True, reason=reason)
    else:
        reopen_offer(database, owner.task_id, now=now)


def drop_unrung_offer(database: sqlite3.Connection, task_id: str) -> None:
    """Remove an offer row for a card Atlas withdrew before any device ever showed it."""
    with transaction(database):
        database.execute(
            "DELETE FROM attention_offers WHERE task_id=? AND outcome='unanswered'", (task_id,)
        )


def reopen_topic(database: sqlite3.Connection, topic_key: str, *, now: float) -> bool:
    """Explicitly allow a previously declined topic again. Returns True if an active suppression
    was reopened."""
    normalized = normalize_topic_key(topic_key)
    candidates = [key for key in dict.fromkeys((topic_key.strip(), normalized)) if key]
    if not candidates:
        return False
    marks = ",".join("?" for _ in candidates)
    with transaction(database):
        changed = database.execute(
            f"UPDATE attention_suppressed_topics SET reopened_at=? "
            f"WHERE topic_key IN ({marks}) AND reopened_at IS NULL",
            (now, *candidates),
        ).rowcount
    return changed > 0


def clear_cooldown(database: sqlite3.Connection, *, now: float) -> int:
    """Clear active unanswered and declined cooldown locks without reopening declined topics."""
    with transaction(database):
        return database.execute(
            "UPDATE attention_offers SET cooldown_cleared_at=? "
            "WHERE cooldown_cleared_at IS NULL AND outcome IN ('unanswered', 'declined') "
            "AND offered_at<=?",
            (now, now),
        ).rowcount


def suppressed_topics(database: sqlite3.Connection) -> tuple[SuppressedTopic, ...]:
    """Every currently suppressed topic, newest decline first."""
    rows = database.execute(
        "SELECT topic_key, topic_label, declined_at, source_task_id "
        "FROM attention_suppressed_topics WHERE reopened_at IS NULL "
        "ORDER BY declined_at DESC, topic_key"
    ).fetchall()
    return tuple(
        SuppressedTopic(
            topic_key=str(row[0]),
            topic_label=str(row[1] or ""),
            declined_at=float(row[2]),
            source_task_id=str(row[3]) if row[3] is not None else None,
        )
        for row in rows
    )


def status(
    database: sqlite3.Connection,
    *,
    now: float,
    zone: ZoneInfo | None,
    policy: AttentionPolicy,
) -> AttentionStatus:
    """Full attention budget snapshot for prompts, Coordinator, and CLI inspection."""
    timezone_known = zone is not None
    if policy.respect_working_hours:
        in_hours = _working_hours_window(now, zone, policy)[0] if zone is not None else False
    else:
        in_hours = True
    recent = _offers_in_last_24h(database, now=now)
    throttled = (
        _active_category_cooldowns(database, now=now, policy=policy)
        if policy.cooldown_scope == "category"
        else ()
    )
    cooldown = (
        None
        if policy.cooldown_scope == "category"
        else _active_cooldown(database, now=now, policy=policy)
    )
    decision = check_offer(database, topic_key=None, now=now, zone=zone, policy=policy)
    block: BlockReason | None = None
    if not decision.allow and decision.reason not in ("allowed", "urgent_bypass", "disabled"):
        block = decision.reason
    return AttentionStatus(
        enabled=policy.enabled,
        timezone_known=timezone_known,
        in_working_hours=in_hours,
        offers_last_24h=len(recent),
        max_unsolicited_per_24h=policy.max_unsolicited_per_24h,
        cooldown_reason=cooldown[0] if cooldown is not None else None,
        cooldown_until=cooldown[1] if cooldown is not None else None,
        next_allowed_at=decision.next_allowed_at,
        can_offer_now=decision.allow,
        block_reason=block,
        suppressed_topics=suppressed_topics(database),
        throttled_categories=throttled,
        cooldown_scope=policy.cooldown_scope,
    )


def format_for_prompt(
    database: sqlite3.Connection,
    *,
    now: float,
    zone: ZoneInfo | None,
    policy: AttentionPolicy,
) -> str:
    """Concise status block for Rounds and Coordinator prompts; empty when unconstrained in
    non-strict mode."""
    current = status(database, now=now, zone=zone, policy=policy)
    if not current.enabled:
        return ""
    constrained = (
        not current.can_offer_now
        or current.cooldown_reason is not None
        or bool(current.throttled_categories)
        or bool(current.suppressed_topics)
        or current.max_unsolicited_per_24h is not None
    )
    if not constrained:
        return ""
    lines = ["Attention budget for unsolicited offers (non-urgent):"]
    if current.max_unsolicited_per_24h is not None:
        lines.append(
            f"- Rolling 24h usage: {current.offers_last_24h}/{current.max_unsolicited_per_24h}."
        )
    if not current.can_offer_now and current.block_reason is not None:
        when = (
            f" until {_format_time(current.next_allowed_at, zone)}"
            if current.next_allowed_at is not None
            else ""
        )
        lines.append(
            f"- Unsolicited offers currently paused ({current.block_reason}{when}); "
            "only surface items with an explicit urgent reason or wait."
        )
    else:
        lines.append("- Unsolicited offers allowed now.")
    if current.throttled_categories:
        listed_cats = ", ".join(
            f"{each.category} (until {_format_time(each.until, zone)})"
            for each in current.throttled_categories[:10]
        )
        lines.append(
            f"- Throttled categories (do not bring unless urgent): {listed_cats}. "
            "A throttle in one category never blocks urgent or unrelated categories."
        )
    if current.suppressed_topics:
        listed = ", ".join(
            f"{each.topic_label or each.topic_key} ({each.topic_key})"
            for each in current.suppressed_topics[:10]
        )
        more = (
            f" (+{len(current.suppressed_topics) - 10} more)"
            if len(current.suppressed_topics) > 10
            else ""
        )
        lines.append(f"- Declined topics (never re-offer unless reopened): {listed}{more}.")
    return "\n".join(lines)


def _format_time(timestamp: float, zone: ZoneInfo | None) -> str:
    moment = datetime.fromtimestamp(timestamp, zone or UTC)
    return moment.strftime("%Y-%m-%d %H:%M %Z").strip()


def _suppressed_topic(database: sqlite3.Connection, topic_key: str) -> SuppressedTopic | None:
    row = database.execute(
        "SELECT topic_key, topic_label, declined_at, source_task_id "
        "FROM attention_suppressed_topics WHERE topic_key=? AND reopened_at IS NULL",
        (topic_key,),
    ).fetchone()
    if row is None:
        return None
    return SuppressedTopic(
        topic_key=str(row[0]),
        topic_label=str(row[1] or ""),
        declined_at=float(row[2]),
        source_task_id=str(row[3]) if row[3] is not None else None,
    )


def _working_hours_window(
    now: float, zone: ZoneInfo, policy: AttentionPolicy
) -> tuple[bool, float | None]:
    local = datetime.fromtimestamp(now, zone)
    if policy.working_hours is not None:
        hours = policy.working_hours
        if hours.hold(local.time()):
            return True, None
        today_start = datetime.combine(local.date(), hours.start, zone)
        if hours.start < hours.end and local.time() >= hours.end:
            next_start = datetime.combine(local.date() + timedelta(days=1), hours.start, zone)
        else:
            next_start = today_start
        return False, next_start.timestamp()

    start_dt = datetime.combine(local.date(), time(policy.fallback_start_hour), zone)
    if policy.fallback_end_hour == 24:
        end_dt = datetime.combine(local.date() + timedelta(days=1), time(0), zone)
    else:
        end_dt = datetime.combine(local.date(), time(policy.fallback_end_hour), zone)
    if start_dt <= local < end_dt:
        return True, None
    if local < start_dt:
        return False, start_dt.timestamp()
    tomorrow_start = datetime.combine(
        local.date() + timedelta(days=1), time(policy.fallback_start_hour), zone
    )
    return False, tomorrow_start.timestamp()


_SEEN_OFFER_SQL = (
    "(EXISTS (SELECT 1 FROM card_seen cs "
    "WHERE cs.card_id = attention_offers.task_id AND cs.card = 'atlas') "
    "OR EXISTS (SELECT 1 FROM action_reviews ar "
    "JOIN card_seen cs ON cs.card_id = ar.card_id AND cs.card = 'approval' "
    "WHERE ar.task_id = attention_offers.task_id))"
)


def _active_category_cooldowns(
    database: sqlite3.Connection, *, now: float, policy: AttentionPolicy
) -> tuple[ThrottledCategory, ...]:
    best_by_cat: dict[str, tuple[CooldownReason, float]] = {}
    if policy.unanswered_cooldown_days > 0:
        unanswered_before = now - policy.unanswered_after_hours * HOUR_SECONDS
        cooldown_window_start = now - policy.unanswered_cooldown_days * DAY_SECONDS
        rows = database.execute(
            "SELECT category, MAX(offered_at) FROM attention_offers "
            "WHERE category<>'' AND outcome='unanswered' AND cooldown_cleared_at IS NULL "
            f"AND offered_at<=? AND offered_at>? AND {_SEEN_OFFER_SQL} GROUP BY category",
            (unanswered_before, cooldown_window_start),
        ).fetchall()
        for raw_cat, offered_at in rows:
            cat = normalize_category(str(raw_cat))
            until = float(offered_at) + policy.unanswered_cooldown_days * DAY_SECONDS
            if cat and until > now:
                best_by_cat[cat] = ("unanswered_cooldown", until)
    if policy.declined_cooldown_days > 0:
        cooldown_window_start = now - policy.declined_cooldown_days * DAY_SECONDS
        rows = database.execute(
            "SELECT category, MAX(COALESCE(resolved_at, offered_at)) FROM attention_offers "
            "WHERE category<>'' AND outcome='declined' AND cooldown_cleared_at IS NULL "
            "AND COALESCE(resolved_at, offered_at)<=? "
            "AND COALESCE(resolved_at, offered_at)>? GROUP BY category",
            (now, cooldown_window_start),
        ).fetchall()
        for raw_cat, at in rows:
            cat = normalize_category(str(raw_cat))
            until = float(at) + policy.declined_cooldown_days * DAY_SECONDS
            prev = best_by_cat.get(cat)
            if cat and until > now and (prev is None or until >= prev[1]):
                best_by_cat[cat] = ("declined_cooldown", until)
    return tuple(
        ThrottledCategory(category=cat, reason=reason, until=until)
        for cat, (reason, until) in sorted(best_by_cat.items(), key=lambda kv: (-kv[1][1], kv[0]))
    )


def _category_cooldown(
    database: sqlite3.Connection, *, category: str, now: float, policy: AttentionPolicy
) -> ThrottledCategory | None:
    for each in _active_category_cooldowns(database, now=now, policy=policy):
        if each.category == category:
            return each
    return None


def _active_cooldown(
    database: sqlite3.Connection, *, now: float, policy: AttentionPolicy
) -> tuple[CooldownReason, float] | None:
    best: tuple[CooldownReason, float] | None = None
    if policy.unanswered_cooldown_days > 0:
        unanswered_before = now - policy.unanswered_after_hours * HOUR_SECONDS
        cooldown_window_start = now - policy.unanswered_cooldown_days * DAY_SECONDS
        row = database.execute(
            "SELECT MAX(offered_at) FROM attention_offers "
            "WHERE outcome='unanswered' AND cooldown_cleared_at IS NULL "
            f"AND offered_at<=? AND offered_at>? AND {_SEEN_OFFER_SQL}",
            (unanswered_before, cooldown_window_start),
        ).fetchone()
        if row is not None and row[0] is not None:
            until = float(row[0]) + policy.unanswered_cooldown_days * DAY_SECONDS
            if until > now:
                best = ("unanswered_cooldown", until)
    if policy.declined_cooldown_days > 0:
        cooldown_window_start = now - policy.declined_cooldown_days * DAY_SECONDS
        row = database.execute(
            "SELECT MAX(COALESCE(resolved_at, offered_at)) FROM attention_offers "
            "WHERE outcome='declined' AND cooldown_cleared_at IS NULL "
            "AND COALESCE(resolved_at, offered_at)<=? "
            "AND COALESCE(resolved_at, offered_at)>?",
            (now, cooldown_window_start),
        ).fetchone()
        if row is not None and row[0] is not None:
            until = float(row[0]) + policy.declined_cooldown_days * DAY_SECONDS
            if until > now and (best is None or until >= best[1]):
                best = ("declined_cooldown", until)
    return best


def _offers_in_last_24h(database: sqlite3.Connection, *, now: float) -> list[float]:
    rows = database.execute(
        "SELECT offered_at FROM attention_offers "
        "WHERE offered_at>? AND offered_at<=? ORDER BY offered_at DESC",
        (now - DAY_SECONDS, now),
    ).fetchall()
    return [float(row[0]) for row in rows]


def _forget(forgetting: Forgetting) -> None:
    with transaction(forgetting.database):
        forgetting.database.execute("DELETE FROM attention_offers")
        forgetting.database.execute("DELETE FROM attention_suppressed_topics")


FORGETTING = (Step("attention budget", Phase.AFTER_THE_SESSIONS, _forget),)
