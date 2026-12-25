"""routines.changed: a client hears that Routines changed, whoever changed it (a run ending in
the worker, a routine's change, a finished run's words), so an open page reads again without a
reload, and looking at Routines writes nothing."""

from contextlib import closing
from datetime import timedelta

from atlas.store.db import connect, transaction
from tests.api.document_records import routine, run_of
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import pages_told, told_of
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until


def test_a_routine_run_ending_in_the_worker_tells_the_client_to_read_routines_again(
    rpc: Rpc, clock: MovableClock
) -> None:
    rpc.event()
    routine_id = routine("Partner portal", clock.now)
    assert told_of(rpc, "routines.changed")
    run = run_of(routine_id, clock.now)
    assert told_of(rpc, "routines.changed")

    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE tasks SET status='completed',result=?,updated_at=? WHERE id=?",
            ("No new partner registrations.", clock.now.timestamp() + 60, run.id),
        )

    assert told_of(rpc, "routines.changed")


def test_a_routine_change_names_routines_and_still_tells_older_desktops(
    rpc: Rpc, clock: MovableClock
) -> None:
    rpc.event()

    routine("Partner portal", clock.now)

    told = until(lambda: rpc.received())
    assert {"type": "routines.changed", "payload": {}} in told
    assert {"type": "pages.changed", "payload": {"pages": ["routines"]}} in told


def test_a_finished_runs_words_changing_names_routines(rpc: Rpc, clock: MovableClock) -> None:
    rpc.event()
    run = run_of(routine("Partner portal", clock.now), clock.now)
    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET status='completed',result='One' WHERE id=?", (run.id,))
    assert until(lambda: "routines" in pages_told(rpc)())
    until(lambda: quiet_for(1.5, pages_told(rpc)))

    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET result='Two' WHERE id=?", (run.id,))

    assert until(lambda: "routines" in pages_told(rpc)())


def test_an_older_runs_words_changing_names_routines(rpc: Rpc, clock: MovableClock) -> None:
    rpc.event()
    routine_id = routine("Partner portal", clock.now)
    older = run_of(routine_id, clock.now)
    run_of(routine_id, clock.now + timedelta(hours=1))
    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET status='completed',result='One'")
    assert until(lambda: "routines" in pages_told(rpc)())
    until(lambda: quiet_for(1.5, pages_told(rpc)))

    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE tasks SET result='Two' WHERE id=?", (older.id,))

    assert until(lambda: "routines" in pages_told(rpc)())


def test_looking_at_routines_writes_nothing(rpc: Rpc, clock: MovableClock) -> None:
    routine_id = routine("Partner portal", clock.now)
    assert until(lambda: "routines" in pages_told(rpc)())

    def remembered() -> bool:
        with closing(connect()) as database:
            return bool(
                database.execute(
                    "SELECT 1 FROM routine_memory WHERE routine_id=?", (routine_id,)
                ).fetchone()
            )

    assert quiet_for(1.5, remembered)
    rpc.call("routine.list", {"run_results": False, "run_words": "start"})
    assert remembered()
