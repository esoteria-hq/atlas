"""One run per Open item at a time, read at pickup (docs/adr/2026-11-15-one-run-per-open-item.md):
a ready Wake-up waits while another on its thread or its Open item is at work, a helper of it
included; never for work waiting on the user, work only queued, work an engine that stopped left
running, for its own helpers, or as the user's chat."""

from contextlib import closing
from datetime import UTC, datetime

from atlas.store import observations, open_item_runs, tasks
from atlas.store.db import connect
from tests.api.document_records import helper_of, work
from tests.api.open_item_cards import an_open_item

AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
NOW = AT.timestamp()


def wake_up(thread: str, version: str, *, item: str | None = None) -> tasks.Task:
    """A Wake-up's task the email `version` on `thread` started, its card on `item`, ready."""
    task = work("event", f"Look into {version}", AT)
    change = observations.Observation(
        "mail.changed", "acme-mail", version, version, NOW, {"message": {"thread_id": thread}}
    )
    with closing(connect()) as database:
        receipt = observations.receive(database, change, NOW).id
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,open_item_id) VALUES(?,NULL,'A look',?,'event',?,?)",
            (task.id, NOW, receipt, item),
        )
        observations.admit(database, receipt, task.id)
        database.execute("UPDATE tasks SET status='ready',lease_until=0 WHERE id=?", (task.id,))
        database.commit()
    return _found(task.id)


def _found(task_id: str) -> tasks.Task:
    with closing(connect()) as database:
        found = tasks.find(database, task_id)
    assert found is not None
    return found


def running(task: tasks.Task) -> None:
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status='running',lease_until=? WHERE id=?", (NOW + 60, task.id)
        )
        database.commit()


def waits_on(task: tasks.Task, wait: str) -> None:
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason=? WHERE id=?", (wait, task.id)
        )
        database.commit()


def held_by(task: tasks.Task) -> str | None:
    with closing(connect()) as database:
        return open_item_runs.held_by(database, _found(task.id), now=NOW, owner="this-engine")


def test_a_wake_up_waits_while_another_on_its_thread_runs_and_one_elsewhere_doesnt() -> None:
    first = wake_up("thread-1", "m1")
    second = wake_up("thread-1", "m2")
    elsewhere = wake_up("thread-2", "m3")

    assert held_by(second) is None
    running(first)
    assert held_by(second) == first.id
    assert held_by(elsewhere) is None
    assert held_by(first) is None


def test_a_wake_up_waits_while_another_on_its_open_item_runs_on_another_thread() -> None:
    item = an_open_item("northwind-pilot", "Northwind's pilot order form is out for signature.")
    dana = wake_up("dana-thread", "m1", item=item)
    signed = wake_up("docusign-thread", "m2", item=item)
    running(dana)

    assert held_by(signed) == dana.id


def test_work_waiting_on_the_user_holds_nothing_and_work_waiting_on_its_helper_does() -> None:
    first = wake_up("thread-1", "m1")
    second = wake_up("thread-1", "m2")
    waits_on(first, "approval")
    assert held_by(second) is None

    waits_on(first, "children")
    helper = helper_of(first, AT)
    assert held_by(second) == first.id
    assert held_by(helper) is None


def test_work_an_engine_that_stopped_left_running_holds_nothing() -> None:
    first = wake_up("thread-1", "m1")
    second = wake_up("thread-1", "m2")
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status='running',owner='gone',lease_until=? WHERE id=?",
            (NOW - 1, first.id),
        )
        database.commit()

    assert held_by(second) is None
    assert held_by(first) is None


def test_the_users_chat_is_never_held() -> None:
    first = wake_up("thread-1", "m1")
    running(first)
    chat = work("chat", "When is the kickoff?", AT)

    assert held_by(chat) is None
