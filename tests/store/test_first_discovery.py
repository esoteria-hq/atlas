"""First discovery's durable rules: who is a new profile, each mailbox's own window, and how
long a conversation that keeps failing is retried."""

import json
import sqlite3
from dataclasses import replace

from atlas.api.first_discovery import bulk
from atlas.integrations.mail_types import MailHeaders
from atlas.store import first_discovery as discovery
from atlas.store import observations
from atlas.store.connections import save_connection
from atlas.store.db import transaction

DAY = 86400


def _connect(database: sqlite3.Connection, address: str, now: float):
    return save_connection(
        database, provider="google", address=address, name="Maya", scopes=(), now=now
    )


def test_only_the_first_start_decides_a_profile_predates_discovery(
    database: sqlite3.Connection,
) -> None:
    discovery.initialize(database, 100.0, preexisting=False)
    discovery.initialize(database, 200.0, preexisting=True)

    state = discovery.state(database)
    assert not state.excluded
    assert state.enabled_at == 100.0


def test_mail_usable_before_discovery_first_ran_excludes_the_profile(
    database: sqlite3.Connection,
) -> None:
    discovery.initialize(database, 100.0, preexisting=True)

    assert discovery.state(database).excluded


def test_a_mailbox_added_later_reads_its_own_recent_month(database: sqlite3.Connection) -> None:
    first = _connect(database, "maya@northwind.io", 10 * DAY)
    later = _connect(database, "maya@personal.io", 24 * DAY)
    assert discovery.enroll(database, first, "mail")
    assert discovery.enroll(database, later, "mail")

    windows = {
        a.connection_id: (a.window_after, a.window_before) for a in discovery.accounts(database)
    }
    assert windows[first.id] == (-20 * DAY, 10 * DAY)
    assert windows[later.id] == (-6 * DAY, 24 * DAY)
    assert discovery.state(database).started_at == 10 * DAY


def _batch(
    database: sqlite3.Connection, connection_id: str, threads: tuple[str, ...] = ("t1",)
) -> discovery.Batch:
    observation = observations.Observation(
        "connection.discovery", connection_id, "batch", "first-discovery:1", 0, {}, "connection"
    )
    receipt = observations.receive(database, observation, 0)
    with transaction(database):
        database.execute(
            "INSERT INTO discovery_batches(observation_id,connection_id,threads_json) "
            "VALUES(?,?,?)",
            (receipt.id, connection_id, json.dumps(threads)),
        )
    batch = discovery.for_observation(database, receipt.id)
    assert batch is not None
    return batch


def test_a_conversation_whose_evidence_keeps_failing_is_left_out_as_unavailable(
    database: sqlite3.Connection,
) -> None:
    mailbox = _connect(database, "maya@northwind.io", 10 * DAY)
    discovery.enroll(database, mailbox, "mail")
    discovery.page(database, mailbox.id, [("t1", 9 * DAY, "m1")], None)
    batch = _batch(database, mailbox.id)

    for _ in range(discovery.MOST_THREAD_READS):
        assert discovery.pending(database, mailbox.id, 4) == ["t1"]
        assert discovery.thread_problem(database, mailbox.id) is None
        discovery.unfinished(database, batch, now=0)

    assert discovery.pending(database, mailbox.id, 4) == []
    assert discovery.thread_problem(database, mailbox.id) == (
        "Some recent conversations are unavailable."
    )
    assert discovery.batches(database) == []


def test_after_forget_everything_the_conversation_a_batch_found_something_in_is_looked_at_again(
    database: sqlite3.Connection,
) -> None:
    mailbox = _connect(database, "maya@northwind.io", 10 * DAY)
    discovery.enroll(database, mailbox, "mail")
    discovery.page(database, mailbox.id, [("t1", 9 * DAY, "m1"), ("t2", 8 * DAY, "m2")], None)
    batch = _batch(database, mailbox.id, ("t1", "t2"))
    for thread in ("t1", "t2"):
        discovery.read_thread(database, mailbox.id, thread, "read")
    found = discovery.Finding(
        "finding-1", None, mailbox.id, "t2", "m2", "request", "", 8 * DAY, None, "key-m2"
    )
    assert discovery.delivered(database, found)
    assert batch.task_id is None

    discovery.settle(database, batch)

    assert discovery.pending(database, mailbox.id, 4) == ["t2"]


def test_a_person_marking_their_own_mail_is_not_bulk() -> None:
    plain = MailHeaders("p", "m", "t", 0.0, "Pricing", None)

    assert not bulk(replace(plain, auto_submitted="no"))
    assert not bulk(plain)
    assert bulk(replace(plain, auto_submitted="auto-replied"))
    assert bulk(replace(plain, precedence="junk"))
    assert bulk(replace(plain, list_id="<news.acme.com>"))
