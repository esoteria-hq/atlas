"""Live engine hooks connecting card settlement, draft revisions, hourly upkeep, and bundled
skill overlays into the closed-loop continual-harness pipeline."""

from __future__ import annotations

import logging
import sqlite3
from collections import defaultdict
from typing import TYPE_CHECKING

from atlas.api import trajectory_skill_learner
from atlas.harness import fast_refiner, refinement_evaluator
from atlas.harness.memory_upkeep import MemoryUpkeep
from atlas.harness.openai_transport import OpenAITransport
from atlas.memory import continual_harness
from atlas.memory.continual_harness import HarnessEntry
from atlas.skills import management
from atlas.store import attribution, cards_log, draft_revisions, forget_hold
from atlas.store.approvals import Card

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

logger = logging.getLogger(__name__)

FAST_REFINER_REVISION_THRESHOLD = 2
FAST_REFINER_COOLDOWN_SECONDS = 300.0
MANAGED_OVERLAY_MARKER = "<!-- managed-by: continual-harness -->"

_META_CARD_KINDS = frozenset({"skill.save", "lessons.offer"})
_SETTLED_STATUSES = frozenset({"sent", "failed", "dismissed"})
_KIND_TARGET_PREFIXES: dict[str, tuple[str, ...]] = {
    "email.send": ("draft:email", "draft:", "email"),
    "slack.send": ("draft:slack", "draft:", "slack"),
    "imessage.send": ("draft:imessage", "draft:", "text"),
    "notes.append": ("draft:notes", "notes"),
    "crm.change": ("tool:crm", "tool:hubspot", "crm"),
    "calendar.change": ("tool:calendar", "calendar"),
    "browser.send": ("tool:browser", "browser"),
}


def on_card_settled(database: sqlite3.Connection, card: Card, *, now: float) -> int:
    """Record closed-loop evaluator outcomes and settled attribution for a terminal approval card.
    Idempotent per card_id and safe under forget_hold."""
    if not forget_hold.free():
        return 0
    if card.status not in _SETTLED_STATUSES or card.kind in _META_CARD_KINDS:
        return 0
    if card.status == "dismissed" and card.decided_by is None:
        return 0
    already = database.execute(
        "SELECT 1 FROM harness_entry_outcomes WHERE card_id = ? LIMIT 1", (card.id,)
    ).fetchone()
    if already is not None:
        return 0
    try:
        state = continual_harness.load_state()
    except RuntimeError as error:
        logger.warning("skipping card settlement outcome: harness state unreadable: %s", error)
        return 0

    matched = _matching_entries(database, state, card)
    acted_on = card.status == "sent"
    failed = card.status == "failed"
    ratio = (cards_log.edit_ratio(card) or 0.0) if acted_on else None
    entry_keys = [f"{entry.kind}:{entry.id}" for entry in matched]
    for key in entry_keys:
        refinement_evaluator.record_invocation_outcome(
            database,
            entry_key=key,
            edit_ratio=ratio,
            acted_on=acted_on,
            failed=failed,
            card_id=card.id,
            now=now,
        )
    _record_settled_attribution(database, card, entry_keys=entry_keys, edit_ratio=ratio, now=now)
    return len(entry_keys)


def _matching_entries(
    database: sqlite3.Connection,
    state: continual_harness.HarnessState,
    card: Card,
) -> list[HarnessEntry]:
    session_notes = _session_harness_notes(database, card.session_id)
    matched: list[HarnessEntry] = []
    for kind, by_id in state.entries.items():
        for entry in by_id.values():
            if entry.scope not in ("candidate", "global"):
                continue
            if _entry_applies(entry, kind, card, session_notes):
                matched.append(entry)
    return matched


def _entry_applies(entry: HarnessEntry, kind: str, card: Card, session_notes: str) -> bool:
    target = entry.target.strip().lower()
    if session_notes and (
        entry.title.lower() in session_notes or entry.id.lower() in session_notes
    ):
        return True
    if kind in ("skill_overlay", "skill_trigger"):
        return bool(target) and target == card.kind.lower()
    if target in ("", "global"):
        return True
    prefixes = _KIND_TARGET_PREFIXES.get(card.kind, (card.kind.lower(),))
    return any(target == prefix or target.startswith(prefix) for prefix in prefixes)


def _session_harness_notes(database: sqlite3.Connection, session_id: str) -> str:
    if not session_id:
        return ""
    rows = database.execute(
        "SELECT n.note FROM message_notes n "
        "JOIN messages m ON m.id = n.message_id "
        "WHERE m.session_id = ? AND n.note LIKE '%Learned harness notes%'",
        (session_id,),
    ).fetchall()
    return "\n".join(str(row[0]).lower() for row in rows if row and row[0])


def _record_settled_attribution(
    database: sqlite3.Connection,
    card: Card,
    *,
    entry_keys: list[str],
    edit_ratio: float | None,
    now: float,
) -> None:
    outcome = f"card.{card.status}"
    exists = database.execute(
        "SELECT 1 FROM attribution_events WHERE card_id = ? AND outcome = ? LIMIT 1",
        (card.id, outcome),
    ).fetchone()
    if exists is not None:
        return
    non_pick = (
        attribution.classify_non_pick(
            seen_at=card.decided_at,
            fate="failed" if card.status == "failed" else "dismissed",
        )
        if card.status != "sent"
        else None
    )
    attribution.record(
        database,
        surface="approval.settled",
        outcome=outcome,
        card_id=card.id,
        card_kind=card.kind,
        session_id=card.session_id,
        harness_entries=entry_keys,
        edit_ratio=edit_ratio,
        non_pick_reason=non_pick,
        now=now,
    )


def maybe_trigger_fast_refinement(connection: RpcConnection, *, now: float) -> bool:
    """Spawn background fast refinement on OneOffTasks once enough unconsumed draft revisions
    accumulate. Returns True when a background pass was scheduled."""
    if not forget_hold.free():
        return False
    side = connection.accounts.side_model
    if side is None:
        return False
    if draft_revisions.count_unconsumed(connection.database) < FAST_REFINER_REVISION_THRESHOLD:
        return False
    connection.agent.one_offs.spawn(
        "fast_refiner",
        _run_fast_refinement_and_sync(
            connection.database,
            side.transport,
            effort=side.effort,
            now=now,
        ),
    )
    return True


async def _run_fast_refinement_and_sync(
    database: sqlite3.Connection,
    transport: OpenAITransport,
    *,
    effort: str,
    now: float,
) -> None:
    try:
        outcome = await fast_refiner.run_fast_refinement(
            database,
            transport,
            effort=effort,
            trigger="draft_revisions",
            now=now,
            cooldown_seconds=FAST_REFINER_COOLDOWN_SECONDS,
        )
        if outcome.applied_count > 0:
            sync_skill_overlays()
    except Exception:
        logger.exception("background fast_refiner pass failed")


async def _run_trajectory_learning_step(
    database: sqlite3.Connection,
    upkeep: MemoryUpkeep,
    *,
    now: float,
    counts: dict[str, int],
) -> None:
    try:
        traj_outcome = await trajectory_skill_learner.run_trajectory_skill_learning(
            database,
            upkeep.transport,
            effort=upkeep.effort,
            now=now,
        )
    except Exception:
        logger.exception("upkeep trajectory_skill_learner pass failed")
        return
    if traj_outcome.saved_count > 0:
        counts["trajectory_skills_saved"] = traj_outcome.saved_count
    if traj_outcome.retired_count > 0:
        counts["trajectory_skills_retired"] = traj_outcome.retired_count


async def run_upkeep_pass(
    database: sqlite3.Connection,
    upkeep: MemoryUpkeep,
    *,
    now: float,
) -> dict[str, int]:
    """Hourly upkeep companion: drain any unconsumed revisions via fast_refiner, evaluate pending
    refinements (promote/auto-rollback/prune), learn from repeated tool-failure recoveries, and
    synchronize managed bundled skill overlays."""
    counts: dict[str, int] = {}
    if not forget_hold.free():
        return counts
    if draft_revisions.count_unconsumed(database) > 0:
        try:
            outcome = await fast_refiner.run_fast_refinement(
                database,
                upkeep.transport,
                effort=upkeep.effort,
                trigger="upkeep_revisions",
                now=now,
            )
            if outcome.applied_count > 0:
                counts["fast_refiner_applied"] = outcome.applied_count
        except Exception:
            logger.exception("upkeep fast_refiner pass failed")
    try:
        eval_counts = refinement_evaluator.evaluate_pending(database, now=now)
    except Exception:
        logger.exception("refinement evaluator pass failed")
    else:
        for key, value in eval_counts.items():
            if key != "held" and value > 0:
                counts[f"refinement_{key}"] = value
    await _run_trajectory_learning_step(database, upkeep, now=now, counts=counts)
    try:
        sync_skill_overlays()
    except Exception:
        logger.exception("skill overlay sync failed")
    return counts


def sync_skill_overlays() -> dict[str, int]:
    """Mirror active continual-harness `skill_overlay` entries into `skills/_overlays/<name>.md`
    and remove managed overlays whose entries were rolled back, archived, or deleted. Manually
    written overlays without `MANAGED_OVERLAY_MARKER` are never modified."""
    counts = {"written": 0, "removed": 0, "skipped": 0}
    try:
        state = continual_harness.load_state()
    except RuntimeError as error:
        logger.warning("skipping skill overlay sync: harness state unreadable: %s", error)
        return counts

    by_skill = _active_overlays_by_skill(state)
    active_skills = _write_managed_overlays(by_skill, counts)
    _remove_stale_managed_overlays(active_skills, counts)
    return counts


def _active_overlays_by_skill(
    state: continual_harness.HarnessState,
) -> dict[str, list[HarnessEntry]]:
    by_skill: dict[str, list[HarnessEntry]] = defaultdict(list)
    for entry in state.entries["skill_overlay"].values():
        if entry.scope in ("candidate", "global") and (name := _skill_name_for(entry)):
            by_skill[name].append(entry)
    return by_skill


def _write_managed_overlays(
    by_skill: dict[str, list[HarnessEntry]], counts: dict[str, int]
) -> set[str]:
    active_skills: set[str] = set()
    for skill_name, entries in sorted(by_skill.items()):
        entries.sort(key=lambda item: item.id)
        try:
            management.save_overlay(skill_name, _render_managed_overlay(entries))
        except ValueError as error:
            logger.warning("skipped managed overlay for %s: %s", skill_name, error)
            counts["skipped"] += 1
        else:
            active_skills.add(skill_name)
            counts["written"] += 1
    return active_skills


def _remove_stale_managed_overlays(active_skills: set[str], counts: dict[str, int]) -> None:
    for skill_name, text in management.list_overlays().items():
        if skill_name in active_skills or not text.lstrip().startswith(MANAGED_OVERLAY_MARKER):
            continue
        try:
            if management.remove_overlay(skill_name):
                counts["removed"] += 1
        except ValueError as error:
            logger.warning("skipped removing managed overlay %s: %s", skill_name, error)


def _skill_name_for(entry: HarnessEntry) -> str:
    target = entry.target.strip()
    if target.lower().startswith("skill:"):
        return target[6:].strip()
    return target or entry.id.strip()


def _render_managed_overlay(entries: list[HarnessEntry]) -> str:
    blocks = [MANAGED_OVERLAY_MARKER, *(f"### {entry.title}\n{entry.content}" for entry in entries)]
    return "\n\n".join(blocks) + "\n"
