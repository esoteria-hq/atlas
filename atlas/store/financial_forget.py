"""Forget everything for each card's worth research: what it read and the copy of the memory it
was handed go, while the money it found stays as it was
(docs/adr/2026-10-31-forget-everything-takes-atlass-wake-ups.md)."""

import json
import sqlite3
from typing import cast

from atlas.store.db import transaction
from atlas.store.financial_models import FORGOTTEN_QUOTE
from atlas.store.forgetting import Forgetting, Phase, Step

# Where findings are kept, as JSON: assessments (the card's, its benefit's, each revision's and the
# research a user's own figure replaced) and each recorded portion of money with what it cites.
_FINDINGS = (
    ("financial_cards", "assessment"),
    ("financial_outcomes", "assessment"),
    ("financial_assessments", "assessment"),
    ("financial_overrides", "original"),
    ("financial_ledger", "evidence"),
    ("financial_ledger", "finding"),
)


def sessions(database: sqlite3.Connection) -> list[str]:
    """The session of every card's worth research, finished or at work."""
    rows = database.execute(
        "SELECT DISTINCT session_id FROM tasks WHERE toolset='financial' ORDER BY session_id"
    ).fetchall()
    return [row[0] for row in rows]


def forget_all(database: sqlite3.Connection) -> None:
    """Empty every kept piece of source material (its refs stay, naming where it came from), give
    every passage a finding quoted the words `FORGOTTEN_QUOTE` (its source, figures, kind, goal
    and reasoning stay, so the money and "How?" read as before), and let go of research at work,
    so its card is researched again from what is left."""
    with transaction(database):
        database.execute(
            "UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,"
            "attempts=0,retry_at=0 WHERE state='researching'"
        )
        database.execute("UPDATE financial_evidence SET content='' WHERE content!=''")
        for table, column in _FINDINGS:
            rows = database.execute(
                f"SELECT rowid,{column} FROM {table} WHERE {column} IS NOT NULL"
            ).fetchall()
            for rowid, encoded in rows:
                found = json.loads(encoded)
                if (forgotten := _without_quotes(found)) != found:
                    database.execute(
                        f"UPDATE {table} SET {column}=? WHERE rowid=?",
                        (json.dumps(forgotten, ensure_ascii=False, separators=(",", ":")), rowid),
                    )


def _without_quotes(value: object) -> object:
    """`value` with every cited passage (a `source` and its `quote`) quoting nothing."""
    if isinstance(value, list):
        return [_without_quotes(item) for item in cast(list[object], value)]
    if not isinstance(value, dict):
        return value
    found = {key: _without_quotes(item) for key, item in cast(dict[str, object], value).items()}
    if found.keys() == {"source", "quote"}:
        found["quote"] = FORGOTTEN_QUOTE
    return found


async def _forget_the_research(forgetting: Forgetting) -> None:
    researched = sessions(forgetting.database)
    forget_all(forgetting.database)
    for session_id in researched:
        await forgetting.stopping.forget_session(session_id)


# Last of the words, so research that starts again while they go reads only what is left.
FORGETTING = (Step("card's worth research", Phase.LAST_OF_THE_WORDS, _forget_the_research),)
