"""Compare simultaneous unasked cards before notices ring, keeping the hold across restarts."""

import sqlite3
import uuid

from atlas import config
from atlas.api import tidy_up
from atlas.harness.agent import Agent
from atlas.store import execution_cards, notifications, open_items_file, tasks, waits
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

HEADING = "Settling new cards"
_AT_ONCE = 16
_RETRY_AFTER = 60.0
_LONGEST = 300.0


class NotificationSettle:
    """One bounded comparison at a time; singles need no model, failures retry once then release."""

    def __init__(self, agent: Agent, database: sqlite3.Connection):
        self._agent, self._database = agent, database

    def tick(self, now: float) -> None:
        database = self._database
        if (
            notifications.SETTLE <= 0
            or database.execute(
                "SELECT 1 FROM task_notifications WHERE settlement_checked=0 LIMIT 1"
            ).fetchone()
            is None
        ):
            return
        with transaction(database):
            if self._finish(now):
                return
            if (
                database.execute(
                    "SELECT 1 FROM task_notifications WHERE delivered=0 AND unasked=1 "
                    "AND device_id IS NULL AND settlement_checked=0 AND settlement_task_id IS NULL "
                    "AND lease_until<=? LIMIT 1",
                    (now,),
                ).fetchone()
                is None
            ):
                return
            rows = database.execute(
                "SELECT id,task_id FROM task_notifications WHERE delivered=0 AND unasked=1 "
                "AND device_id IS NULL AND settlement_checked=0 AND settlement_task_id IS NULL "
                "AND (settlement_attempts=0 OR lease_until<=?) ORDER BY created_at,id LIMIT ?",
                (now, _AT_ONCE),
            ).fetchall()
            pending: list[tuple[str, str]] = []
            for notice, card in rows:
                if notifications.open_need(database, card) is None:
                    notifications.settle(database, [card])
                else:
                    pending.append((notice, card))
            if not pending:
                return
            if len(pending) == 1:
                database.execute(
                    "UPDATE task_notifications SET settlement_checked=1 WHERE id=?",
                    (pending[0][0],),
                )
                return
            if tasks.queued_count(database) >= config.execution_policy().queued_tasks:
                database.executemany(
                    "UPDATE task_notifications SET settlement_checked=1 "
                    "WHERE id=? AND created_at<=?",
                    [(notice, now - _LONGEST) for notice, _ in pending],
                )
                return
            task = self._agent.admit(
                uuid.uuid4().hex,
                HEADING,
                trigger="round",
                toolset="tidy_up",
                model_text=_opening(database, [card for _, card in pending], now),
                surface="settle",
            )
            database.executemany(
                "UPDATE task_notifications SET settlement_task_id=?,"
                "settlement_attempts=settlement_attempts+1 WHERE id=?",
                [(task.id, notice) for notice, _ in pending],
            )
            database.execute(
                "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
            )

    def _finish(self, now: float) -> bool:
        database, working = self._database, False
        rows = database.execute(
            "SELECT DISTINCT t.id,t.status,t.wait_reason,t.created_at FROM task_notifications n "
            "JOIN tasks t ON t.id=n.settlement_task_id WHERE n.settlement_checked=0"
        ).fetchall()
        for task_id, status, reason, began in rows:
            going = status in TASKS.group("going") or (
                status == "waiting" and reason in waits.ENDS_BY_ITSELF
            )
            if status == "waiting" and not going or going and now - began >= _LONGEST:
                tasks.stop(database, task_id, now=now)
                self._agent.stop_descendants(task_id)
                status = "stopped"
                going = False
            if going:
                working = True
                continue
            database.execute(
                "UPDATE task_notifications SET settlement_checked=CASE WHEN ?='completed' "
                "OR settlement_attempts>=2 THEN 1 ELSE 0 END,settlement_task_id=NULL,"
                "lease_until=MAX(lease_until,CASE WHEN ?='completed' OR settlement_attempts>=2 "
                "THEN ? ELSE ? END) "
                "WHERE settlement_task_id=? AND settlement_checked=0",
                (status, status, now, now + _RETRY_AFTER, task_id),
            )
        return working


def _opening(database: sqlite3.Connection, pending: list[str], now: float) -> str:
    cards = [card for card_id in pending if (card := execution_cards.find(database, card_id))]
    home = tidy_up.on_home(database, now)[:40]
    closed = open_items_file.closed_listed(database)
    return (
        "This is the notification settle, after new cards waited two minutes. Compare the "
        "pending cards with one another, the cards already on Home and the closed items below. "
        "Merge only cards about the same problem: keep the useful decision on one card, withdraw "
        "the duplicate with why, and close its item as merged into the kept item's id. Keep "
        "pending questions and approvals intact; retain distinct asks or prepared actions. Do "
        "not decide an approval. Read sources if needed; finish "
        "quietly when these are distinct. Never make a card, ask the user or change their apps.\n"
        "Pending cards:\n"
        + tidy_up.cards_context(database, cards)
        + "\n\nCards on Home:\n"
        + tidy_up.cards_context(database, home)
        + "\n\nClosed items (the 50 most recently closed, one line each; read one by its id for "
        "its block, search_closed for more):\n" + closed
    )
