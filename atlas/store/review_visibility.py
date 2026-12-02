"""Separate rep-facing reviews from internal receipts and active action preparation."""

import sqlite3

# The payload key that marks a `skill.save` row as the record of a skill the skill review saved
# itself (`approvals.skill_suggestions.save_now`): it never waited on the user, so no list of
# cards shows it, and What Atlas did says Atlas did it on its own.
SAVED_BY_ATLAS = "saved_by_atlas"
# Those rows, as SQL over `approvals`.
SAVED_BY_ATLAS_SQL = f"kind = 'skill.save' AND json_extract(payload, '$.{SAVED_BY_ATLAS}') = 1"


def internal(database: sqlite3.Connection, card_id: str) -> bool:
    """Hide requested receipts, the records of skills the skill review saved itself, and active
    preparation; recovered pending cards stay visible."""
    row = database.execute(
        "SELECT 1 FROM requested_actions WHERE action_id=? UNION ALL "
        f"SELECT 1 FROM approvals WHERE id=? AND {SAVED_BY_ATLAS_SQL} UNION ALL "
        "SELECT 1 FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
        "JOIN task_steps s ON s.task_id=r.task_id AND s.call_id=a.tool_call_id "
        "JOIN tasks t ON t.id=r.task_id "
        "WHERE r.card_id=? AND s.status='started' AND t.status='running' LIMIT 1",
        (card_id, card_id, card_id),
    )
    return row.fetchone() is not None


def hidden(database: sqlite3.Connection, card_id: str) -> bool:
    """Kept from the user's view: `internal`, or a draft of background work the Coordinator hasn't
    shown (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md)."""
    return internal(database, card_id) or held(database, card_id)


def held(database: sqlite3.Connection, card_id: str) -> bool:
    """A draft whose work reported to the Coordinator, which hasn't shown it."""
    from atlas.store import coordinator_reports

    row = database.execute(
        "WITH RECURSIVE up(id,parent_id) AS (SELECT t.id,t.parent_id FROM action_reviews r "
        "JOIN tasks t ON t.id=r.task_id WHERE r.card_id=? UNION ALL SELECT t.id,t.parent_id "
        "FROM tasks t JOIN up ON t.id=up.parent_id) SELECT id FROM up WHERE parent_id IS NULL",
        (card_id,),
    ).fetchone()
    return row is not None and coordinator_reports.holds(database, row[0])


def hidden_cards(database: sqlite3.Connection, card_ids: list[str]) -> set[str]:
    """Read internal and Coordinator-held visibility for a batch of cards."""
    if not card_ids:
        return set()
    marks = ",".join("?" for _ in card_ids)
    rows = database.execute(
        "WITH RECURSIVE up(card_id,id,parent_id) AS ("
        "SELECT r.card_id,t.id,t.parent_id FROM action_reviews r JOIN tasks t ON t.id=r.task_id "
        f"WHERE r.card_id IN ({marks}) UNION ALL "
        "SELECT u.card_id,t.id,t.parent_id FROM tasks t JOIN up u ON t.id=u.parent_id), "
        "held AS (SELECT u.card_id FROM up u JOIN tasks t ON t.id=u.id "
        "LEFT JOIN coordinator_reports r ON r.task_id=t.id "
        "WHERE u.parent_id IS NULL AND ((r.task_id IS NOT NULL AND r.decision IS NOT 'show') "
        "OR (r.task_id IS NULL AND EXISTS (SELECT 1 FROM execution_cards c WHERE c.task_id=t.id) "
        "AND (t.subagent_type IN ('routineRun','openItemCheck') "
        "OR (t.subagent_type='brief' AND t.trigger='event')) "
        "AND NOT EXISTS (SELECT 1 FROM stuck_cards s WHERE s.task_id=t.id)))) "
        f"SELECT id FROM approvals WHERE id IN ({marks}) AND ("
        f"id IN (SELECT action_id FROM requested_actions) OR ({SAVED_BY_ATLAS_SQL}) "
        "OR id IN (SELECT card_id FROM held) "
        "OR id IN (SELECT r.card_id FROM action_reviews r JOIN approvals a ON a.id=r.card_id "
        "JOIN task_steps s ON s.task_id=r.task_id AND s.call_id=a.tool_call_id "
        "JOIN tasks t ON t.id=r.task_id WHERE s.status='started' AND t.status='running'))",
        [*card_ids, *card_ids],
    )
    return {str(row[0]) for row in rows}
