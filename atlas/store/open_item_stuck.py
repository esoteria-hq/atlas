"""Surface stuck Open items once with a stuck card, and release it once they move or stop."""

from __future__ import annotations

import sqlite3

from atlas.store import execution_cards, open_item_health, open_items, stuck_cards, stuck_needs

STUCK_KEY = "open-item-stuck:"
STUCK_TITLE = "An item stuck with no progress"
_CHECK_KEY = "check:"


def release_for_item(database: sqlite3.Connection, item_id: str) -> None:
    """Release any stuck-item card and user Stop hold for `item_id`."""
    stuck_cards.release(database, STUCK_KEY + item_id)


def _is_still_stuck(database: sqlite3.Connection, item_id: str) -> bool:
    item = open_items.get(database, item_id)
    if item is None or item.status != "open" or item.monitoring != "active":
        return False
    health = open_item_health.health_of(database, item_id)
    return (
        health is not None
        and health.checks_without_progress >= open_item_health.STUCK_CHECK_THRESHOLD
    )


def _release_stale(database: sqlite3.Connection) -> None:
    rows = database.execute(
        "SELECT DISTINCT c.origin_id FROM execution_cards c "
        "JOIN stuck_cards s ON s.task_id=c.task_id "
        "WHERE c.origin_kind='follow' AND c.origin_id LIKE ? "
        "UNION SELECT key FROM stopped_checks WHERE key LIKE ?",
        (STUCK_KEY + "%", STUCK_KEY + "%"),
    ).fetchall()
    for (key,) in rows:
        key_str = str(key)
        if not _is_still_stuck(database, key_str.removeprefix(STUCK_KEY)):
            stuck_cards.release(database, key_str)


def _stuck_reason(
    item: open_items.Item,
    checks: int,
    latest_attempt: open_item_health.Attempt | None,
) -> str:
    subject = " ".join(item.text.split()).rstrip(".!?")
    detail = (
        " ".join(latest_attempt.summary.split()).split(". ")[0].rstrip(".!?")
        if latest_attempt is not None
        else ""
    )
    candidates: list[str] = []
    if subject and detail:
        candidates.append(f"Atlas checked “{subject}” {checks} times with no progress: {detail}.")
    if subject:
        candidates.append(f"Atlas checked “{subject}” {checks} times with no progress.")
    if detail:
        candidates.append(f"Atlas checked this item {checks} times with no progress: {detail}.")
    fallback = f"Atlas checked this item {checks} times with no progress."
    return next(
        (line for line in candidates if stuck_needs.refusal(line, "try_again", None) is None),
        fallback,
    )


def _should_skip(database: sqlite3.Connection, item_id: str, now: float) -> bool:
    return (
        stuck_cards.raised(database, STUCK_KEY + item_id) is not None
        or stuck_cards.raised(database, _CHECK_KEY + item_id) is not None
        or bool(execution_cards.live_cards(database, item_id, now=now))
    )


def surface_stuck(database: sqlite3.Connection, now: float) -> list[str]:
    """Release stale stuck-item cards and raise one card per newly stuck active Open item."""
    _release_stale(database)
    raised: list[str] = []
    for item in open_items.open_now(database):
        if item.monitoring != "active":
            continue
        health = open_item_health.health_of(database, item.id)
        if (
            health is None
            or health.checks_without_progress < open_item_health.STUCK_CHECK_THRESHOLD
        ):
            continue
        if _should_skip(database, item.id, now):
            continue
        recent = open_item_health.attempts_of(database, item.id, limit=1)
        reason = _stuck_reason(item, health.checks_without_progress, recent[0] if recent else None)
        key = STUCK_KEY + item.id
        card_id = stuck_cards.raise_card(
            database,
            key=key,
            title=STUCK_TITLE,
            reason=reason,
            now=now,
            fix="try_again",
            open_item_id=item.id,
        )
        if stuck_cards.raised(database, key) == card_id:
            raised.append(card_id)
    return raised
