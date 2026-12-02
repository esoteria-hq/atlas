"""Old observations shed their source context and are pruned without scanning every row."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from typing import cast

from atlas.store import observations
from atlas.store.db import connect

DAY = 86400.0
START = 1791558000.0


def received(
    database: sqlite3.Connection, source: observations.ObservationSource, resource: str, at: float
) -> observations.Observation:
    observation = observations.Observation(
        source, "acme", resource, "v1", at, {"message": {"thread_id": "t", "text": "Body"}}
    )
    observations.receive(database, observation, at)
    observations.cancel(database, observation, why="handled")
    return observation


def steps(database: sqlite3.Connection, run: Callable[[], object]) -> int:
    """SQLite virtual-machine steps a call takes: proportional to the rows it visits."""
    counted = [0]

    def count() -> int:
        counted[0] += 1
        return 0

    database.set_progress_handler(count, 1)
    try:
        run()
    finally:
        database.set_progress_handler(None, 1)
    return counted[0]


def test_upkeep_and_admission_visit_only_the_observations_they_can_change() -> None:
    with closing(connect()) as database:
        for number in range(2000):
            received(database, "mail.changed", "m" + str(number), START)
        observations.forget_context(database, START + 2 * DAY)
        assert steps(database, lambda: observations.forget_context(database, START + 3 * DAY)) < 400
        assert steps(database, lambda: observations.pending(database, ["acme"])) < 400


def test_old_handled_observations_are_pruned_but_promise_identities_and_recent_ones_stay() -> None:
    with closing(connect()) as database:
        received(database, "mail.changed", "old", START)
        promise = received(database, "atlas.commitment", "k_1", START)
        recent = received(database, "mail.changed", "recent", START + 80 * DAY)
        observations.forget_context(database, START + 91 * DAY)
        kept = {row[0] for row in database.execute("SELECT resource FROM proactive_observations")}
        assert kept == {promise.resource, recent.resource}
        assert observations.receive(database, recent, START + 91 * DAY).duplicate
        assert observations.receive(database, promise, START + 91 * DAY).duplicate


def test_a_pruned_observation_takes_its_app_item_with_it() -> None:
    with closing(connect()) as database:
        old = observations.Observation(
            "mail.changed",
            "acme",
            "old",
            "v1",
            START,
            {"message": {"thread_id": "t", "subject": "Pilot plan", "from": "priya@acme.com"}},
        )
        observations.receive(database, old, START)
        observations.cancel(database, old, why="handled")
        assert database.execute("SELECT count(*) FROM app_items").fetchone()[0] == 1
        observations.forget_context(database, START + 91 * DAY)
        assert database.execute("SELECT count(*) FROM app_items").fetchone()[0] == 0


def _left_asleep(database: sqlite3.Connection, observation: observations.Observation) -> None:
    """The Decision model's verdict on `observation`: asleep, as `ambient_decision` keeps it."""
    row = observations.receive(database, observation, observation.occurred_at).id
    database.execute(
        "INSERT INTO ambient_decisions(observation_id,decided_at,woke,model) VALUES(?,?,0,'jev-1')",
        (row, observation.occurred_at),
    )
    observations.cancel(database, observation, why="The Decision model found nothing to wake for")


def _words(database: sqlite3.Connection, resource: str) -> object:
    found = observations.last_kept(database, "mail.changed", "acme", resource)
    return cast(dict[str, object], found.context["message"]).get("text") if found else None


def test_an_email_left_asleep_keeps_its_words_while_it_may_turn_out_a_miss() -> None:
    with closing(connect()) as database:
        asleep = observations.Observation(
            "mail.changed", "acme", "asleep", "v1", START, {"message": {"text": "Body"}}
        )
        _left_asleep(database, asleep)
        received(database, "mail.changed", "handled", START)

        observations.forget_context(database, START + 2 * DAY)
        assert (_words(database, "asleep"), _words(database, "handled")) == ("Body", None)

        observations.forget_context(database, START + observations.MISS_WITHIN + 60)
        assert _words(database, "asleep") is None
        [kept] = database.execute(
            "SELECT json_extract(context_json,'$.message.text'),"
            "json_extract(context_json,'$.context_expired') FROM proactive_observations "
            "WHERE resource='asleep'"
        ).fetchall()
        assert kept == (None, 1)
