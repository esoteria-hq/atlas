"""A card's family of tasks (its work, follow-ups and helpers) is found through an index on each
task's parent, never one SQLite builds for the query: live 2026-10-26 it built one over 4,100
tasks at every card, twice a card, 1.5 s of each card list."""

from contextlib import closing

from atlas.store import execution_cards
from atlas.store.db import connect


def test_finding_a_cards_family_never_builds_a_throwaway_index() -> None:
    with closing(connect()) as database:
        sent: list[str] = []
        database.set_trace_callback(sent.append)
        execution_cards.family(database, "card")
        database.set_trace_callback(None)
        [query] = [each for each in sent if "WITH RECURSIVE" in each]
        plan = database.execute("EXPLAIN QUERY PLAN " + query).fetchall()

    steps = " | ".join(str(row[-1]) for row in plan)
    assert "AUTOMATIC" not in steps, steps
