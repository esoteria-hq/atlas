"""Durable first-time mail discovery admission, coverage, batches and successful delivery."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Literal

from atlas.store import tasks
from atlas.store.connections import Connection
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Sessions, Step
from atlas.store.lifecycles import TASKS
from atlas.text_security import redact

MOST_FINDINGS = 3
# Reads of one conversation before it is left out of coverage as unavailable.
MOST_THREAD_READS = 3
WINDOW_DAYS = 30
type Kind = Literal["request", "promise", "stalled"]


@dataclass(frozen=True)
class State:
    excluded: bool
    started_at: float | None
    window_after: float | None
    first_card_at: float | None
    enabled_at: float | None


@dataclass(frozen=True)
class Account:
    connection_id: str
    provider: str
    account_key: str
    grants: str
    cursor: str | None
    complete: bool
    checked: int
    problem: str | None
    retry_at: float
    window_before: float

    @property
    def window_after(self) -> float:
        return self.window_before - WINDOW_DAYS * 86400


@dataclass(frozen=True)
class Batch:
    observation_id: str
    task_id: str | None
    connection_id: str
    threads_json: str
    settled: bool
    attempts: int
    retry_at: float

    @property
    def threads(self) -> list[str]:
        return json.loads(self.threads_json)


@dataclass(frozen=True)
class Finding:
    identity: str
    task_id: str | None
    connection_id: str
    thread_id: str
    message_id: str
    kind: Kind
    quote: str
    published_at: float
    seen_at: float | None
    message_key: str
    outcome_id: str = ""


def state(database: sqlite3.Connection) -> State:
    row = database.execute(
        "SELECT excluded,started_at,window_after,first_card_at,enabled_at "
        "FROM first_discovery WHERE id=1"
    ).fetchone()
    return State(bool(row[0]), *row[1:])


def findings(database: sqlite3.Connection) -> list[Finding]:
    return [
        Finding(*r)
        for r in database.execute("SELECT * FROM discovery_findings ORDER BY published_at,identity")
    ]


def accounts(database: sqlite3.Connection) -> list[Account]:
    return [Account(*r) for r in database.execute("SELECT * FROM discovery_accounts")]


def initialize(database: sqlite3.Connection, now: float, preexisting: bool) -> None:
    """The first engine to run discovery marks when it began; mail usable before then
    (`preexisting`) means an existing profile, which never gets catch-up onboarding."""
    with transaction(database):
        current = state(database)
        if current.enabled_at is None:
            database.execute(
                "UPDATE first_discovery SET enabled_at=?,excluded=MAX(excluded,?) WHERE id=1",
                (now, current.started_at is None and preexisting),
            )


def enroll(database: sqlite3.Connection, connection: Connection, grants: str) -> bool:
    """Enroll once, preserving the original usable-access clock and the profile-wide ceiling.
    Each account reads its own 30 days before it became usable, so a mailbox added later is
    read where its recent mail is."""
    with transaction(database):
        current = state(database)
        if current.excluded or len(findings(database)) >= MOST_FINDINGS:
            return False
        database.execute(
            "INSERT OR IGNORE INTO discovery_account_identities VALUES(?,?,?)",
            (connection.id, connection.provider, connection.account_key),
        )
        if current.started_at is None:
            database.execute(
                "UPDATE first_discovery SET started_at=?,window_after=? WHERE id=1",
                (connection.connected_at, connection.connected_at - WINDOW_DAYS * 86400),
            )
        held = database.execute(
            "SELECT grants FROM discovery_accounts WHERE connection_id=?", (connection.id,)
        ).fetchone()
        if held:
            if held[0] != grants:
                database.execute(
                    "UPDATE discovery_accounts SET grants=?,problem=NULL,retry_at=0 "
                    "WHERE connection_id=?",
                    (grants, connection.id),
                )
            return True
        if _restore_account(database, connection, grants):
            return True
        database.execute(
            "INSERT INTO discovery_accounts(connection_id,provider,account_key,grants,"
            "window_before) VALUES(?,?,?,?,?)",
            (
                connection.id,
                connection.provider,
                connection.account_key,
                grants,
                connection.connected_at,
            ),
        )
        return True


def _restore_account(
    database: sqlite3.Connection,
    connection: Connection,
    grants: str,
) -> bool:
    previous = next(
        (
            a
            for a in accounts(database)
            if a.provider == connection.provider and a.account_key == connection.account_key
        ),
        None,
    )
    if previous is None:
        return False
    database.execute(
        "INSERT INTO discovery_accounts(connection_id,provider,account_key,grants,cursor,complete,"
        "window_before) VALUES(?,?,?,?,?,?,?)",
        (
            connection.id,
            connection.provider,
            connection.account_key,
            grants,
            previous.cursor,
            previous.complete,
            previous.window_before,
        ),
    )
    database.execute(
        "INSERT INTO discovery_threads(connection_id,thread_id,received,message_id,checked,"
        "read_signature,attempts) SELECT ?,t.thread_id,t.received,t.message_id,"
        "t.checked,"
        "t.read_signature,t.attempts FROM discovery_threads t WHERE t.connection_id=?",
        (connection.id, previous.connection_id),
    )
    database.execute(
        "UPDATE discovery_accounts SET checked=(SELECT COUNT(*) FROM discovery_threads "
        "WHERE connection_id=? AND checked=1) WHERE connection_id=?",
        (connection.id, connection.id),
    )
    for batch in batches(database):
        if (
            batch.connection_id == previous.connection_id
            and batch.task_id
            and active(database, batch.task_id)
        ):
            tasks.stop(database, batch.task_id, now=connection.connected_at, cancel_routines=False)
    database.execute(
        "UPDATE discovery_batches SET settled=1 WHERE connection_id=?",
        (previous.connection_id,),
    )
    database.execute(
        "DELETE FROM discovery_threads WHERE connection_id=?", (previous.connection_id,)
    )
    database.execute(
        "DELETE FROM discovery_accounts WHERE connection_id=?", (previous.connection_id,)
    )
    return True


def participating(database: sqlite3.Connection, connection_id: str) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM discovery_accounts WHERE connection_id=?", (connection_id,)
        ).fetchone()
        is not None
    )


def page(
    database: sqlite3.Connection,
    connection_id: str,
    headers: list[tuple[str, float, str]],
    cursor: str | None,
) -> None:
    """Checkpoint references and the next page together; no copied mail bodies."""
    with transaction(database):
        database.executemany(
            "INSERT OR IGNORE INTO discovery_threads(connection_id,thread_id,received,message_id) "
            "VALUES(?,?,?,?)",
            [(connection_id, thread, at, message) for thread, at, message in headers],
        )
        database.execute(
            "UPDATE discovery_accounts SET cursor=?,complete=?,problem=NULL,retry_at=0 "
            "WHERE connection_id=?",
            (cursor, cursor is None, connection_id),
        )


def pending(
    database: sqlite3.Connection, connection_id: str, limit: int, *, now: float = float("inf")
) -> list[str]:
    """The next conversations to give a batch, newest first: those nobody was given yet before
    one a finding came from, which a run may look at again for another obligation."""
    return [
        r[0]
        for r in database.execute(
            "SELECT thread_id FROM discovery_threads t WHERE connection_id=? "
            "AND checked=0 AND retry_at<=? AND attempts<? "
            "ORDER BY EXISTS(SELECT 1 FROM discovery_findings f WHERE f.thread_id=t.thread_id),"
            "received DESC,thread_id LIMIT ?",
            (connection_id, now, MOST_THREAD_READS, limit),
        )
    ]


def listed(database: sqlite3.Connection, connection_id: str, thread: str) -> bool:
    """Whether the conversation is one of the mailbox's month that discovery reads, in whichever
    batch: a finding there is kept even when another batch's run found it."""
    return (
        database.execute(
            "SELECT 1 FROM discovery_threads WHERE connection_id=? AND thread_id=?",
            (connection_id, thread),
        ).fetchone()
        is not None
    )


def batches(database: sqlite3.Connection) -> list[Batch]:
    return [
        Batch(*r)
        for r in database.execute("SELECT * FROM discovery_batches WHERE settled=0 ORDER BY rowid")
    ]


def for_task(database: sqlite3.Connection, task_id: str) -> Batch | None:
    row = database.execute("SELECT * FROM discovery_batches WHERE task_id=?", (task_id,)).fetchone()
    return Batch(*row) if row else None


def for_observation(database: sqlite3.Connection, observation_id: str) -> Batch | None:
    row = database.execute(
        "SELECT * FROM discovery_batches WHERE observation_id=?", (observation_id,)
    ).fetchone()
    return Batch(*row) if row else None


def settle(database: sqlite3.Connection, batch: Batch) -> None:
    """A finished run's batch: each conversation it was given and read is checked, but one it
    found something in, which may hold another obligation and comes back once the rest of the
    month has been given (`pending`)."""
    # Forget everything takes the run away from both its batch and its finding (task None), and
    # they still match, so the conversation is still looked at again.
    found = {f.thread_id for f in findings(database) if f.task_id == batch.task_id}
    threads = [thread for thread in batch.threads if thread not in found]
    with transaction(database):
        database.executemany(
            "UPDATE discovery_threads SET checked=1 WHERE connection_id=? AND thread_id=? "
            "AND read_signature!='' AND problem IS NULL",
            [(batch.connection_id, thread) for thread in threads],
        )
        database.execute(
            "UPDATE discovery_batches SET settled=1 WHERE observation_id=?", (batch.observation_id,)
        )
        database.execute(
            "UPDATE discovery_accounts SET checked=(SELECT COUNT(*) FROM discovery_threads "
            "WHERE connection_id=? AND checked=1) WHERE connection_id=?",
            (batch.connection_id, batch.connection_id),
        )


def unfinished(database: sqlite3.Connection, batch: Batch, now: float) -> None:
    """Retire a batch whose evidence could not be confirmed, counting one more attempt on each
    conversation it left unchecked; one that keeps failing is left out as unavailable."""
    with transaction(database):
        release_batch(database, batch)
        database.executemany(
            "UPDATE discovery_threads SET attempts=attempts+1,retry_at=?,"
            "problem=CASE WHEN attempts+1>=? THEN ? ELSE problem END "
            "WHERE connection_id=? AND thread_id=? AND checked=0",
            [
                (
                    now + 60,
                    MOST_THREAD_READS,
                    "This conversation could not be investigated.",
                    batch.connection_id,
                    thread,
                )
                for thread in batch.threads
            ],
        )


def problem(database: sqlite3.Connection, connection_id: str, words: str, now: float) -> None:
    database.execute(
        "UPDATE discovery_accounts SET problem=?,retry_at=? WHERE connection_id=?",
        (redact(words)[:500], now + 60, connection_id),
    )


def identity(message_id: str, quote: str, kind: Kind) -> str:
    return hashlib.sha256(
        json.dumps([message_id, " ".join(quote.split()), kind]).encode()
    ).hexdigest()


def delivered(
    database: sqlite3.Connection,
    finding: Finding,
) -> bool:
    """Reserve a successfully published finding atomically; rollback with its card on failure."""
    with transaction(database):
        if (
            (
                finding.outcome_id
                and any(f.outcome_id == finding.outcome_id for f in findings(database))
            )
            or len(findings(database)) >= MOST_FINDINGS
            or database.execute(
                "SELECT 1 FROM discovery_findings WHERE identity=?", (finding.identity,)
            ).fetchone()
        ):
            return False
        database.execute(
            "INSERT INTO discovery_findings VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                finding.identity,
                finding.task_id,
                finding.connection_id,
                finding.thread_id,
                finding.message_id,
                finding.kind,
                finding.quote,
                finding.published_at,
                finding.seen_at,
                finding.message_key,
                finding.outcome_id,
            ),
        )
        database.execute(
            "UPDATE first_discovery SET first_card_at=COALESCE(first_card_at,?) WHERE id=1",
            (finding.published_at,),
        )
        return True


def seen(database: sqlite3.Connection, task_id: str, now: float) -> None:
    database.execute(
        "UPDATE discovery_findings SET seen_at=COALESCE(seen_at,?) WHERE task_id=?",
        (now, task_id),
    )


def active(database: sqlite3.Connection, task_id: str) -> bool:
    task = tasks.find(database, task_id)
    return bool(task and task.status not in TASKS.group("finished"))


def owned_mail(
    database: sqlite3.Connection, connection_id: str, thread: str, message: str, sender: str = ""
) -> bool:
    """An accepted mail-event workflow retains its source even when paused; one narrowed to
    messages from someone (`sent_by`) owns only theirs."""
    from atlas.store import event_ownership, routines

    name, address = parseaddr(sender)
    for routine in routines.list_routines(database):
        if not routine.enabled and not event_ownership.paused(database, routine.id):
            continue
        trigger = json.loads(routine.trigger_json)
        sent_by: list[str] = trigger.get("sent_by") or []
        if (
            trigger.get("kind") == "event"
            and trigger.get("source") in {"mail.changed", "graph.mail"}
            and trigger.get("connection_id") == connection_id
            and trigger.get("resource") in (None, "", thread, message)
            and (
                not sent_by
                or not address
                or event_ownership.sent_by_matches(sent_by, [name], [address])
            )
        ):
            return True
    return False


def read_thread(
    database: sqlite3.Connection, connection_id: str, thread: str, signature: str
) -> None:
    database.execute(
        "UPDATE discovery_threads SET read_signature=?,problem=NULL,retry_at=0 "
        "WHERE connection_id=? AND thread_id=?",
        (signature, connection_id, thread),
    )


def unreadable_thread(
    database: sqlite3.Connection, connection_id: str, thread: str, words: str, now: float
) -> None:
    database.execute(
        "UPDATE discovery_threads SET problem=?,retry_at=?,attempts=attempts+1 "
        "WHERE connection_id=? AND thread_id=?",
        (
            redact(words)[:500] or "This conversation is unavailable.",
            now + 60,
            connection_id,
            thread,
        ),
    )


def thread_problem(database: sqlite3.Connection, connection_id: str) -> str | None:
    rows = database.execute(
        "SELECT attempts<? FROM discovery_threads WHERE connection_id=? AND checked=0 "
        "AND problem IS NOT NULL",
        (MOST_THREAD_READS, connection_id),
    ).fetchall()
    if any(r[0] for r in rows):
        return "Some recent conversations are unavailable; I will retry them."
    return "Some recent conversations are unavailable." if rows else None


def unpublish(database: sqlite3.Connection, identity: str) -> None:
    """Failed card publication reserves no delivery slot or first-value timestamp."""
    database.execute("DELETE FROM discovery_findings WHERE identity=?", (identity,))
    database.execute(
        "UPDATE first_discovery SET first_card_at="
        "(SELECT MIN(published_at) FROM discovery_findings) WHERE id=1"
    )


def message_key(database: sqlite3.Connection, connection_id: str, provider_id: str) -> str:
    """Provider message identity belongs to the account, not a replaceable connection row."""
    row = database.execute(
        "SELECT provider,account_key FROM discovery_account_identities WHERE connection_id=?",
        (connection_id,),
    ).fetchone()
    if row is None:
        raise ValueError("This discovery account is unavailable.")
    return json.dumps([row[0], row[1], provider_id])


def same_account(database: sqlite3.Connection, first: str, second: str) -> bool:
    return bool(
        database.execute(
            "SELECT 1 FROM discovery_account_identities a JOIN discovery_account_identities b "
            "ON a.provider=b.provider AND a.account_key=b.account_key "
            "WHERE a.connection_id=? AND b.connection_id=?",
            (first, second),
        ).fetchone()
    )


def related_outcomes(
    database: sqlite3.Connection, connection_id: str, threads: list[str]
) -> list[dict[str, object]]:
    """Bounded pointers retain researched goals across replacement connection rows."""
    rows = database.execute(
        "SELECT DISTINCT i.id,i.goal_key,i.text,i.status,i.monitoring FROM open_items i, "
        "json_each(i.sources_json) s JOIN discovery_account_identities a "
        "ON a.connection_id=json_extract(s.value,'$.connection_id') "
        "JOIN discovery_account_identities b ON a.provider=b.provider "
        "AND a.account_key=b.account_key "
        "WHERE b.connection_id=? AND json_extract(s.value,'$.resource') IN "
        "(SELECT value FROM json_each(?)) LIMIT 20",
        (connection_id, json.dumps(threads)),
    ).fetchall()
    return [
        {"id": r[0], "goal_key": r[1], "text": r[2][:200], "status": r[3], "monitoring": r[4]}
        for r in rows
    ]


def release_batch(database: sqlite3.Connection, batch: Batch) -> None:
    """Retire an interrupted batch without claiming its conversations were checked."""
    database.execute(
        "UPDATE discovery_batches SET settled=1 WHERE observation_id=?",
        (batch.observation_id,),
    )


def sessions(database: sqlite3.Connection) -> list[str]:
    """The sessions of first discovery's batches: the user's recent mail it read, what it saved
    or noted and the cards it brought from that mail, which Forget everything forgets."""
    rows = database.execute(
        "SELECT DISTINCT session_id FROM tasks"
        " WHERE parent_id IS NULL AND toolset='first_discovery'"
    ).fetchall()
    return [row[0] for row in rows]


def forget_words(database: sqlite3.Connection, now: float) -> None:
    """Forget everything, after first discovery's sessions went: it keeps how far it got (each
    account's coverage, its batches and the identity of each finding, so it neither runs again
    nor brings the same finding twice) but no finding's quote, and a finding whose card went
    counts as seen, so Home doesn't announce a card that isn't there."""
    database.execute(
        "UPDATE discovery_findings SET quote='',"
        "seen_at=CASE WHEN task_id IS NULL THEN COALESCE(seen_at,?) ELSE seen_at END",
        (now,),
    )


# Its quotes after its sessions: a finding whose card went with them counts as seen.
FORGETTING = (
    Sessions("first discovery", sessions),
    Step(
        "first discovery's quotes",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_words(forgetting.database, forgetting.now),
    ),
)
