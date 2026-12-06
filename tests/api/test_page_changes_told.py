"""pages.changed and connections.changed: a client first hears every page the engine follows,
so it reads those once and then waits to be told; a new card, document or connection names its
page (live 2026-11-06: Calendar said no calendar was connected after Google was), and nothing
changed tells nothing."""

from contextlib import closing

from atlas.store.connections import save_connection
from atlas.store.db import connect, transaction
from tests.api.document_records import brief, card_of_run, routine, run_of
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import heard_since, pages_told, settled, told_of
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until


def test_a_connection_made_outside_the_window_tells_the_client(
    rpc: Rpc, clock: MovableClock
) -> None:
    rpc.event()
    with closing(connect()) as database:
        save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=("https://www.googleapis.com/auth/calendar",),
            now=clock.now.timestamp(),
        )

    assert told_of(rpc, "connections.changed")


def test_nothing_changed_tells_nothing(rpc: Rpc) -> None:
    assert quiet_for(2.5, heard_since(rpc, "routines.changed"))
    assert quiet_for(0.1, heard_since(rpc, "connections.changed"))


def test_a_client_first_hears_every_page_the_engine_follows(rpc: Rpc) -> None:
    first = rpc.event()

    assert first == {
        "type": "pages.changed",
        "payload": {
            "pages": [
                "cards",
                "documents",
                "routines",
                "upcoming",
                "connections",
                "money",
                "rolodex",
                "model",
                "browser",
                "calendar",
                "trail",
                "chats",
            ]
        },
    }


def test_a_new_card_tells_the_client_to_read_the_cards_again(rpc: Rpc, clock: MovableClock) -> None:
    rpc.event()
    routine_id = routine("Partner portal", clock.now)
    run = run_of(routine_id, clock.now)

    card_of_run(run, routine_id, clock.now)
    with closing(connect()) as database, transaction(database):
        database.execute("UPDATE execution_cards SET visible=1 WHERE task_id=?", (run.id,))

    assert until(lambda: "cards" in pages_told(rpc)())


def test_a_new_document_tells_the_client_to_read_documents_again(
    rpc: Rpc, clock: MovableClock
) -> None:
    rpc.event()

    brief("morning", for_date=clock.now.date().isoformat(), at=clock.now)

    assert until(lambda: "documents" in pages_told(rpc)())


def test_a_brief_whose_run_ended_names_documents_with_no_brief_delivery(
    rpc: Rpc, clock: MovableClock
) -> None:
    # This engine runs no briefs, so nothing but the look publishes what the run wrote.
    rpc.event()
    identity = brief("morning", for_date=clock.now.date().isoformat(), at=clock.now, body="")
    settled(rpc)

    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE tasks SET status='completed',result='Three meetings today.'"
            " WHERE id=(SELECT task_id FROM briefs WHERE id=?)",
            (identity,),
        )

    assert until(lambda: "documents" in pages_told(rpc)())


def test_a_connection_made_names_connections(rpc: Rpc, clock: MovableClock) -> None:
    rpc.event()

    with closing(connect()) as database:
        save_connection(
            database,
            provider="google",
            address="dana@northwind.io",
            name="Dana",
            scopes=("https://www.googleapis.com/auth/calendar",),
            now=clock.now.timestamp(),
        )

    assert until(lambda: "connections" in pages_told(rpc)())


def test_after_the_first_word_nothing_changed_tells_nothing(rpc: Rpc) -> None:
    rpc.event()

    assert quiet_for(2.5, pages_told(rpc))
