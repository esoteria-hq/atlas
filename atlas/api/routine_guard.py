"""Recheck admitted routine dependencies without changing that execution's saved authority: work
that can't go on is a stuck card with a fix the engine carries out, never a question
(`.scratch/card-system/spec.md` decisions 7 and 17)."""

import json
import sqlite3
import uuid
from dataclasses import dataclass

from pydantic import ValidationError

from atlas.api import routine_readiness
from atlas.api.contracts.routines import RoutineSaveParams
from atlas.harness.agent import Agent, Clock
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.store import connections, execution_cards, lost_access, stuck_cards, tasks, waits
from atlas.store.db import transaction
from atlas.store.question_steps import ASK_USER_QUESTION


@dataclass
class Environment:
    clock: Clock
    cloud_computer: CloudComputer | None
    # The engine's providers, which a web watch's recheck asks for its monitors.
    providers: Providers | None = None


@dataclass
class ExecutionConnection:
    database: sqlite3.Connection
    agent: Agent
    accounts: Environment


def ready(connection: ExecutionConnection, task: tasks.Task) -> bool:
    """A dependency the routine needs and lacks makes its card stuck (`stuck`)."""
    card = execution_cards.find(connection.database, task.id)
    if card is None or card.routine_id is None or card.definition_json == "{}":
        return True
    try:
        # A run admitted before routines were four fields has no trigger to check.
        definition = RoutineSaveParams.model_validate_json(card.definition_json)
    except ValidationError:
        return True
    try:
        # A run being admitted is a run of a routine that is on.
        routine_readiness.check(
            connection, definition.model_copy(update={"id": card.routine_id, "enabled": True})
        )
        return True
    except ValueError as error:
        reason = str(error)
    stuck(connection, task, reason)
    return False


def stuck(connection: ExecutionConnection, task: tasks.Task, reason: str) -> None:
    """The work can't go on until the user fixes what `reason` says. A routine's run whose account
    needs reconnecting waits for it with no card of its own, the connection's own stuck card
    telling the user once (`lost_access.wait_for`); other work waits, its card stuck with Connect
    when an account it reads isn't connected (it carries on once connected), else Try again, which
    checks again; Stop as on every stuck card. Work this run no longer has (the user stopped it
    while the run awaited) is left as it is."""
    database, now = connection.database, connection.accounts.clock().timestamp()
    connector = _lost_connector(database, task)
    with transaction(database):
        if not tasks.owned(database, task):
            return
        # The accounts it waits on and its wait land together, or neither does.
        if connector and lost_access.wait_for(database, task.id, connector):
            tasks.finish(
                database, task, "waiting", now=now, wait_reason=lost_access.HELD, result=reason
            )
            return
        tasks.finish(
            database,
            task,
            "waiting",
            now=now,
            wait_reason=waits.CONNECT if connector else waits.TRY_AGAIN,
            result=reason,
        )
        stuck_cards.stuck(
            database,
            task.id,
            reason,
            now=now,
            fix="connect" if connector else "try_again",
            connector=connector,
        )


def ask(connection: ExecutionConnection, task: tasks.Task, question: str) -> None:
    """Ask the rep for what only they can give (`question`, answered in their own words), on the
    owning card's own question version."""
    now = connection.accounts.clock().timestamp()
    with transaction(connection.database):
        connection.database.execute(
            "INSERT INTO task_steps VALUES(?,?,?,?,'completed',?)",
            (
                task.id,
                "readiness:" + uuid.uuid4().hex,
                ASK_USER_QUESTION,
                json.dumps({"questions": [{"question": question}]}),
                json.dumps({"message": question}),
            ),
        )
        tasks.finish(
            connection.database, task, "waiting", now=now, wait_reason="answer", result=question
        )


def _lost_connector(database: sqlite3.Connection, task: tasks.Task) -> str | None:
    """The provider of an account the work reads (the one its routine's app event comes from, or
    its observation's) that isn't connected any more; None when every one is."""
    card_id = execution_cards.owning_card(database, task.id, discussions=False)
    card = execution_cards.find(database, card_id) if card_id else None
    trigger: dict[str, object] = (
        json.loads(card.definition_json if card else "{}").get("trigger") or {}
    )
    watched = trigger.get("connection_id")
    read: set[object] = {
        *([watched] if watched else []),
        *(
            row[0]
            for row in database.execute(
                "SELECT connection_id FROM proactive_observations WHERE task_id=?",
                (card_id or task.id,),
            )
        ),
    }
    lost = [
        account.provider
        for account in connections.list_connections(database)
        if account.id in read and account.state != "connected"
    ]
    return lost[0] if lost else None
