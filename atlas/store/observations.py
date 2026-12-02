"""Verified source observations persist independently of task admission and communication."""

import hashlib
import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, TypedDict, cast

from atlas.store import app_items, event_ownership, github_events, linear_events, review_sources
from atlas.store.connections import Connection
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.store.lifecycles import TASKS
from atlas.store.proactive_lifecycles import WAKE_UPS, WakeUpStage

KEEP_DAYS = 90
DAY = 86400.0
# A miss (the Cards log): the user wrote on the thread of a change left asleep within this long.
MISS_WITHIN = 3 * DAY
# A change left asleep keeps its words while it may turn out a miss, for `atlas trace misses`.
ASLEEP_WORDS_KEPT = MISS_WITHIN

_IMMUTABLE_CONTEXT_KEYS = (
    "account_grants",
    "recording_id",
    "write_up_id",
    "route",
    "binding_revision",
    "subtype",
    "deleted_ts",
    "selected_resource",
    "item",
    "routine_id",
    "watch_id",
    "watch_revision",
    "device_id",
    "connector",
    "device_scope_key",
    "campaign_id",
    "campaign_revision",
    "from_user",
)

# The changes that bring someone else's words to Atlas: a message (an email, a Slack, Teams or
# Google Chat message, a text), a Linear issue's change, or an outside system's post to a webhook.
# A run one of them started changes no routine by itself (`api.routine_tool`), unless the user
# wrote it (`from_user`); as in Grok Bot, an event's wake never carries the trusted routine marker.
OUTSIDE_MESSAGES = frozenset(
    {
        "mail.changed",
        "graph.mail",
        "slack.thread",
        "graph.teams",
        "google.chat",
        "device.imessage",
        "custom.webhook",
        "linear.issue",
    }
)

# The same for a routine's run an outside system's delivery started or joined without an
# Observation, read by its occurrence: GitHub's (`github:<delivery id>`) and Linear's
# (`linear:<receipt>`).
OUTSIDE_DELIVERIES = (github_events.OCCURRENCE, linear_events.OCCURRENCE)


type ObservationSource = Literal[
    "atlas.check",
    "atlas.commitment",
    "atlas.meeting",
    "atlas.round",
    "business.changed",
    "connection.ready",
    "connection.discovery",
    "custom.webhook",
    "declared.changed",
    "device.file",
    "device.imessage",
    "device.note",
    "device.obsidian",
    "device.ready",
    "google.calendar",
    "google.chat",
    "google.drive",
    "google.meet",
    "graph.calendar",
    "graph.drive",
    "graph.mail",
    "graph.teams",
    "graph.transcripts",
    "linear.issue",
    "mail.changed",
    "slack.thread",
]
# The sources naming a whole new account or Mac rather than one thing in it: what starts its
# Connection assessment.
WHOLE_CONNECTION: frozenset[ObservationSource] = frozenset({"connection.ready", "device.ready"})


@dataclass(frozen=True)
class Observation:
    source: ObservationSource
    connection_id: str
    resource: str
    version: str
    occurred_at: float
    context: dict[str, object]
    # What started the look: an app's event, a connection's review, an Open item's Next check
    # come due (`atlas.check`), the hourly round (`atlas.round`: the Open item it found needing
    # work now) or the hourly tidy-up (`atlas.round` too: the item's card it found out of date).
    origin: Literal["event", "connection", "check", "round", "tidy_up"] = "event"


class SourceGrant(TypedDict):
    connection_id: str
    grants: str


@dataclass(frozen=True)
class Admission:
    """What an observation was admitted under, which every later reread must still match: the
    source binding's route and revision, the observed account's grants (`grants_of`) and, for a
    promise read across several accounts, each account's grants."""

    route: str | None
    binding_revision: int | str | None
    account_grants: str | None
    source_grants: list[SourceGrant]


def admission_of(observation: Observation) -> Admission:
    """The stored keys as written; absent ones are None (no source grants: an empty list)."""
    context = observation.context
    route = context.get("route")
    return Admission(
        route if isinstance(route, str) else None,
        cast(int | str | None, context.get("binding_revision")),
        cast(str | None, context.get("account_grants")),
        cast(list[SourceGrant], context.get("source_grants", [])),
    )


@dataclass(frozen=True)
class Receipt:
    id: str
    observation: Observation
    task_id: str | None
    admitted: bool
    duplicate: bool = False


def receive(database: sqlite3.Connection, observation: Observation, now: float) -> Receipt:
    with transaction(database):
        inserted = database.execute(
            "INSERT OR IGNORE INTO proactive_observations(id,source,connection_id,resource,version,"
            "occurred_at,received_at,context_json,origin_kind,admitted,stage) "
            "VALUES(?,?,?,?,?,?,?,?,?,0,'pending')",
            (
                uuid.uuid4().hex,
                observation.source,
                observation.connection_id,
                observation.resource,
                observation.version,
                observation.occurred_at,
                now,
                json.dumps(context_of(observation)),
                observation.origin,
            ),
        )
        inserted = inserted.rowcount
        row = database.execute(
            f"SELECT id,task_id,stage IN {WAKE_UPS.sql('handled')} FROM proactive_observations "
            "WHERE source=? AND connection_id=? AND resource=? AND version=?",
            (
                observation.source,
                observation.connection_id,
                observation.resource,
                observation.version,
            ),
        ).fetchone()
        if inserted:
            app_items.keep(database, row[0], observation)
            review_sources.changed(
                database, observation.source, observation.connection_id, observation.resource
            )
            event_ownership.capture(
                database,
                row[0],
                observation.source,
                observation.connection_id,
                observation.resource,
                observation.context,
            )
    return Receipt(row[0], observation, row[1], bool(row[2]), not inserted)


def receipt_id(database: sqlite3.Connection, observation: Observation) -> str | None:
    """The id the observation is kept under; None when it isn't kept."""
    row = database.execute(
        "SELECT id FROM proactive_observations "
        "WHERE source=? AND connection_id=? AND resource=? AND version=?",
        (observation.source, observation.connection_id, observation.resource, observation.version),
    ).fetchone()
    return row[0] if row else None


def find(database: sqlite3.Connection, receipt_id: str) -> Observation | None:
    """The observation a receipt keeps, its context as stored now; None once it is pruned."""
    row = database.execute(
        "SELECT source,connection_id,resource,version,occurred_at,context_json,origin_kind "
        "FROM proactive_observations WHERE id=?",
        (receipt_id,),
    ).fetchone()
    return (
        Observation(row[0], row[1], row[2], row[3], row[4], json.loads(row[5]), row[6])
        if row
        else None
    )


def last_kept(
    database: sqlite3.Connection, source: str, connection_id: str, resource: str
) -> Observation | None:
    """The newest observation of the resource whose context is still kept; None when there is
    none, or once only references remain (`forget_context`: a day after its work was handled,
    three for a change left asleep)."""
    row = database.execute(
        "SELECT source,connection_id,resource,version,occurred_at,context_json,origin_kind "
        "FROM proactive_observations WHERE source=? AND connection_id=? AND resource=? "
        "AND context_kept=1 ORDER BY sequence DESC LIMIT 1",
        (source, connection_id, resource),
    ).fetchone()
    return (
        Observation(row[0], row[1], row[2], row[3], row[4], json.loads(row[5]), row[6])
        if row
        else None
    )


def pending(database: sqlite3.Connection, connection_ids: list[str]) -> list[Observation]:
    """Oldest unadmitted observations, fairly per connection; held ones wait aside until one of
    their paused workflows changes. A round's Wake-up (`atlas.round`) is left out: it starts
    when the round asks, or never (`api.round_wake_ups`); so is a Next check's (`atlas.check`),
    which the pass that wrote it writes again until it starts (`proactive.next_check_wakes`)."""
    marks = ",".join("?" for _ in connection_ids)
    return [
        Observation(row[0], row[1], row[2], row[3], row[4], json.loads(row[5]), row[6])
        for row in database.execute(
            "WITH eligible AS (SELECT *,ROW_NUMBER() OVER (PARTITION BY connection_id "
            "ORDER BY received_at,id) AS position FROM proactive_observations o "
            f"WHERE stage IN {WAKE_UPS.sql('unadmitted')} "
            "AND source NOT IN ('atlas.round','atlas.check') "
            "AND (stage<>'held' OR EXISTS(SELECT 1 FROM "
            "json_each(o.held_owners) h LEFT JOIN routines r "
            "ON r.id=json_extract(h.value,'$.routine_id') "
            "WHERE r.revision IS NOT json_extract(h.value,'$.revision'))) "
            f"AND (connection_id IN ({marks}) OR source IN "
            "('atlas.meeting','atlas.commitment','device.ready','custom.webhook',"
            "'device.file','device.imessage','device.note','device.obsidian'))) "
            "SELECT source,connection_id,resource,version,occurred_at,context_json,origin_kind "
            "FROM eligible ORDER BY position,received_at,id LIMIT 20",
            connection_ids,
        )
    ]


def hold(database: sqlite3.Connection, receipt_id: str, owners: list[tuple[str, int]]) -> None:
    """Set the observation aside for its paused workflows at these revisions; Resume, Stop, an
    edit or deletion changes a revision and returns it to `pending`."""
    held = [{"routine_id": owner, "revision": revision} for owner, revision in owners]
    _move(database, receipt_id, "held", held_owners=json.dumps(held))


def cancel(database: sqlite3.Connection, observation: Observation, *, why: str) -> None:
    """It never becomes work, for `why` (an Admin's words, `atlas trace why`). One that already
    started work, or never will, stays as it is: the work it woke went ahead."""
    with transaction(database):
        receipt = receipt_id(database, observation)
        if receipt is not None:
            _move(database, receipt, "cancelled", why=why)


def admit(database: sqlite3.Connection, receipt_id: str, task_id: str) -> bool:
    """In the caller's transaction: the change starts the work `task_id`. False, changing
    nothing, when it already started work or never will."""
    return _move(
        database, receipt_id, "admitted", task_id=task_id, sources=WAKE_UPS.group("unadmitted")
    )


def taken_over(database: sqlite3.Connection, receipt_id: str, task_id: str) -> bool:
    """In the caller's transaction: the routine the user chose takes over the change it started,
    its run `task_id` (`event_choices`)."""
    return _move(database, receipt_id, "admitted", task_id=task_id, sources=("admitted",))


def stage(database: sqlite3.Connection, receipt_id: str) -> WakeUpStage | None:
    """Where the change kept as `receipt_id` stands; None once it is pruned."""
    row = database.execute(
        "SELECT stage FROM proactive_observations WHERE id=?", (receipt_id,)
    ).fetchone()
    return row[0] if row else None


def _move(
    database: sqlite3.Connection,
    receipt_id: str,
    to: WakeUpStage,
    *,
    why: str | None = None,
    since: float | None = None,
    task_id: str | None = None,
    held_owners: str | None = None,
    sources: tuple[WakeUpStage, ...] | None = None,
    where: str = "",
    args: tuple[object, ...] = (),
) -> bool:
    """The one write of a change's stage (`WAKE_UPS`), and with it of the five columns the
    release before reads the stage from: `admitted`, `task_id`, `closed_reason`,
    `waiting_reason` with `waiting_since`, and `held_owners`. A held change that waits for
    another reason stays held for its routines."""
    sets: dict[str, object]
    if to == "waiting" or (to == "held" and held_owners is None):
        sets = {"waiting_reason": why, "waiting_since": since}
    elif to == "held":
        sets = {"held_owners": held_owners}
    elif to == "admitted":
        sets = {"task_id": task_id, "admitted": 1, "waiting_reason": None, "waiting_since": None}
    else:
        sets = {"admitted": 1, "closed_reason": why, "waiting_reason": None, "waiting_since": None}
    return WAKE_UPS.move(
        database, receipt_id, to, sources=sources, sets=sets, where=where, args=args
    )


def decided_item(database: sqlite3.Connection, receipt_id: str) -> str | None:
    """The Open item the Decision model guessed a change it let through is about, by id; None for
    none."""
    row = database.execute(
        "SELECT item_id FROM ambient_decisions WHERE observation_id=?", (receipt_id,)
    ).fetchone()
    return row[0] if row and row[0] and row[0] != "none" else None


def decided_score(database: sqlite3.Connection, receipt_id: str, question: str) -> float:
    """How sure the Decision model was that the yes question `question` holds for a change it let
    through; 0 when it wasn't asked."""
    row = database.execute(
        "SELECT json_extract(scores_json,'$.' || ?) FROM ambient_decisions WHERE observation_id=?",
        (question, receipt_id),
    ).fetchone()
    return float(row[0]) if row and row[0] is not None else 0.0


# The thread a change belongs to: an email's thread (its resource is the message), else the
# resource itself (a Slack thread, an issue, a PR), as SQL over the row named `o`. The Cards log
# reads it too (`wake_up_rows`).
THREAD = "COALESCE(json_extract(o.context_json,'$.message.thread_id'),o.resource)"


def thread_of(observation: Observation) -> str:
    message = observation.context.get("message")
    thread = (
        cast(dict[str, object], message).get("thread_id") if isinstance(message, dict) else None
    )
    return str(thread) if thread else observation.resource


def waiting_wake_up(
    database: sqlite3.Connection, observation: Observation, item: str | None
) -> str | None:
    """The Wake-up an app's change started on the same deal that still waits to start (ready,
    with no run yet), by its task: one whose changes are on this change's thread, or whose card
    belongs to the Open item `item`, the one already citing this change's source. A change that
    arrives then shares it (`joined`) instead of starting a run of its own, which would find
    nothing the shared run hadn't read (docs/adr/2026-11-15-one-run-per-open-item.md). None when
    there is none: a Wake-up that started read its app once, so a later change has its own."""
    row = database.execute(
        "SELECT t.id FROM tasks t JOIN execution_cards c ON c.task_id=t.id "
        "JOIN proactive_observations first ON first.id=c.origin_id "
        "WHERE t.status='ready' AND t.parent_id IS NULL AND t.toolset='wake_up' "
        "AND c.origin_kind='event' AND first.origin_kind='event' "
        "AND NOT EXISTS (SELECT 1 FROM runs r WHERE r.task_id=t.id) "
        "AND (c.open_item_id=? OR EXISTS (SELECT 1 FROM proactive_observations o "
        f"WHERE o.task_id=t.id AND o.connection_id=? AND {THREAD}=?)) "
        "ORDER BY t.created_at,t.id LIMIT 1",
        (item, observation.connection_id, thread_of(observation)),
    ).fetchone()
    return str(row[0]) if row else None


def joined(database: sqlite3.Connection, task_id: str) -> list[dict[str, object]]:
    """The changes that joined the Wake-up `task_id` after the one that started it
    (`waiting_wake_up`), oldest first: each one's app, account, thread, when it arrived and, for a
    message, its subject and sender. Empty for work no change joined."""
    return [
        {
            "source": row[0],
            "connection_id": row[1],
            "thread": row[2],
            "received_at": row[3],
            **({"subject": row[4]} if row[4] else {}),
            **({"from": row[5]} if row[5] else {}),
        }
        for row in database.execute(
            f"SELECT o.source,o.connection_id,{THREAD},o.received_at,"
            "json_extract(o.context_json,'$.message.subject'),"
            "json_extract(o.context_json,'$.message.sender.address') "
            "FROM proactive_observations o JOIN execution_cards c ON c.task_id=o.task_id "
            "WHERE o.task_id=? AND o.id<>c.origin_id ORDER BY o.received_at,o.rowid",
            (task_id,),
        )
    ]


def replied_since(
    database: sqlite3.Connection,
    observation_id: str,
    since: float,
    *,
    before: float | None = None,
    by: Literal["the user", "others"] = "the user",
) -> bool:
    """Whether the user (or, `by` others, anyone else) wrote on the thread of the change
    `observation_id` names after `since`, and before `before` when given: for the user, the
    situation a card prepared from it moved on (.scratch/proactivity/spec.md, still true)."""
    return first_written(database, observation_id, since, before=before, by=by) is not None


def first_written(
    database: sqlite3.Connection,
    observation_id: str,
    since: float,
    *,
    before: float | None = None,
    by: Literal["the user", "others"] = "the user",
) -> float | None:
    """When the user (or, `by` others, anyone else) first wrote on the thread of the change
    `observation_id` names after `since`, and before `before` when given; None when nobody did."""
    row = database.execute(
        f"SELECT o.connection_id,{THREAD} FROM proactive_observations o WHERE o.id=?",
        (observation_id,),
    ).fetchone()
    if row is None:
        return None
    whose = "=1" if by == "the user" else " IS NOT 1"
    return database.execute(
        f"SELECT MIN(o.received_at) FROM proactive_observations o WHERE o.connection_id=? "
        f"AND {THREAD}=? AND o.received_at>? AND o.received_at<? "
        f"AND json_extract(o.context_json,'$.from_user'){whose}",
        (row[0], row[1], since, float("inf") if before is None else before),
    ).fetchone()[0]


def waiting(
    database: sqlite3.Connection, observation: Observation, *, why: str, now: float
) -> None:
    """It waits to be admitted, for `why`: kept once, from when that began, until it changes."""
    with transaction(database):
        receipt = receipt_id(database, observation)
        if receipt is not None:
            _wait(database, receipt, why, now)


def waiting_on(
    database: sqlite3.Connection, connection_ids: list[str] | None, *, why: str, now: float
) -> None:
    """Every Observation waiting of these accounts (all, with None) waits for `why`."""
    marks = ",".join("?" * len(connection_ids or []))
    which = "" if connection_ids is None else f" AND connection_id IN ({marks})"
    with transaction(database):
        for (receipt,) in database.execute(
            f"SELECT id FROM proactive_observations WHERE stage IN {WAKE_UPS.sql('unadmitted')}"
            f" AND waiting_reason IS NOT ?{which}",
            (why, *(connection_ids or [])),
        ).fetchall():
            _wait(database, receipt, why, now)


def _wait(database: sqlite3.Connection, receipt: str, why: str, now: float) -> None:
    """The change waits for `why` from `now`, unless it already does: a held one stays held."""
    for to in ("waiting", "held"):
        if _move(
            database,
            receipt,
            to,
            why=why,
            since=now,
            sources=("pending", "waiting") if to == "waiting" else ("held",),
            where="waiting_reason IS NOT ?",
            args=(why,),
        ):
            return


def grants_of(account: Connection) -> str:
    """Stable granted product and settings identity; reconnect alone is not a new finding."""
    return hashlib.sha256(
        json.dumps([account.scopes, account.settings], sort_keys=True).encode()
    ).hexdigest()


def woken_by_an_outside_message(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the work `task_id` (a root task) was started by, or took in, a message someone
    other than the user wrote (`OUTSIDE_MESSAGES`), is a routine's run an outside delivery
    started or joined (`OUTSIDE_DELIVERIES`), or is a turn of Atlas's own GitHub's news started
    (`github_events.woke_atlas`); a message is the user's own only when its observation says so
    (`from_user`), so one that can't tell counts as someone else's."""
    rows = database.execute(
        "SELECT source,json_extract(context_json,'$.from_user') FROM proactive_observations "
        "WHERE task_id=?",
        (task_id,),
    ).fetchall()
    occurrences = database.execute(
        "SELECT occurrence FROM routine_runs WHERE task_id=?1"
        " UNION ALL SELECT occurrence FROM routine_run_changes WHERE task_id=?1",
        (task_id,),
    ).fetchall()
    return (
        any(source in OUTSIDE_MESSAGES and not from_user for source, from_user in rows)
        or any(str(occurrence).startswith(OUTSIDE_DELIVERIES) for (occurrence,) in occurrences)
        or github_events.woke_atlas(database, task_id)
    )


def context_of(observation: Observation) -> dict[str, object]:
    """Keep bounded temporary source evidence and explicit references, never a source mirror."""
    context = observation.context
    encoded = json.dumps(context, ensure_ascii=False)
    if len(encoded.encode()) <= 16000:
        return context
    return {
        "snapshot_excerpt": encoded[:10000],
        "context_truncated": True,
        "complete_history": False,
        **{key: context.get(key) for key in _IMMUTABLE_CONTEXT_KEYS},
        "source_grants": context.get("source_grants", []),
        "message": _message_reference(context),
        # What changed in a document since Atlas last read it is bounded, and is what the Decision
        # model reads of it (`drive_changes.described`).
        "since_last_read": context.get("since_last_read"),
        # So are a document's new comments, and the time of its newest one is what the next read of
        # them starts from (`api.drive_comments`).
        "new_comments": context.get("new_comments"),
        "comments_read_to": context.get("comments_read_to"),
        "source_reference": {
            "source": observation.source,
            "connection_id": observation.connection_id,
            "resource": observation.resource,
            "version": observation.version,
        },
        "next": "Retrieve actual current source data before deciding or claiming completeness.",
    }


def unrecordable(observation: Observation) -> str | None:
    """Why `receive` can't keep `observation`, or None when it can: its context holds a value
    JSON can't (bytes, a cycle). The same on every try, unlike a failure to read the source."""
    try:
        json.dumps(context_of(observation))
    except (TypeError, ValueError) as error:
        return str(error)
    return None


def forget_context(database: sqlite3.Connection, now: float) -> None:
    """Retain replay identity and short references after a day (an email's thread, subject and
    sender among them, so an Admin can still find it), or for a change the Decision model left
    asleep after `ASLEEP_WORDS_KEPT`; temporary retry evidence expires.

    Handled observations are pruned after `KEEP_DAYS`, far past any source's catch-up or
    redelivery window (mail catch-up is at most 30 days), so a replay within it still dedupes.
    Promise and meeting identities stay: their existence is what marks them observed. Each call
    visits only rows it can change, so callers may run it often, though every few minutes does."""
    references = ",".join(
        f"'{key}',json_extract(context_json,'$.{key}')" for key in _IMMUTABLE_CONTEXT_KEYS
    )
    with transaction(database):
        database.execute(
            "UPDATE proactive_observations SET context_kept=0,context_json=json_object("
            "'source_reference',json_object('source',source,'connection_id',connection_id,"
            "'resource',resource,'version',version)," + references + ","
            "'source_grants',COALESCE(json_extract(context_json,'$.source_grants'),json('[]')),"
            "'message',json_object('thread_id',json_extract(context_json,'$.message.thread_id'),"
            "'subject',json_extract(context_json,'$.message.subject'),"
            "'sender',json_object('address',"
            "json_extract(context_json,'$.message.sender.address'))),"
            "'context_expired',json('true')) "
            f"WHERE stage IN {WAKE_UPS.sql('handled')} AND context_kept=1 AND received_at<? "
            "AND (received_at<? OR NOT EXISTS (SELECT 1 FROM ambient_decisions d "
            "WHERE d.observation_id=proactive_observations.id AND d.woke=0))",
            (now - DAY, now - ASLEEP_WORDS_KEPT),
        )
        database.execute(
            "DELETE FROM proactive_observations WHERE id IN (SELECT o.id FROM "
            f"proactive_observations o WHERE o.stage IN {WAKE_UPS.sql('handled')} "
            "AND o.received_at<? "
            "AND o.source NOT IN ('atlas.commitment','atlas.meeting') AND NOT EXISTS("
            "SELECT 1 FROM tasks t WHERE t.id=o.task_id AND t.status IN "
            f"{TASKS.sql('unfinished')}) LIMIT 500)",
            (now - KEEP_DAYS * DAY,),
        )


def forget_all(database: sqlite3.Connection) -> None:
    """Forget every observation of a source or a promise, with its app item and owners: the
    user's Forget everything. A meeting's stays, as its write-up does, so the write-up isn't
    investigated again (`promise_observations.ready_meetings`), and so does one a first
    discovery batch names, as the batch does."""
    with transaction(database):
        database.execute(
            "DELETE FROM proactive_observations WHERE source<>'atlas.meeting' "
            "AND id NOT IN (SELECT observation_id FROM discovery_batches)"
        )


def noticed(
    database: sqlite3.Connection,
    source: str,
    connection_id: str,
    resource: str,
    *,
    by_reader: bool = False,
) -> bool:
    """A notice the provider sent (with `by_reader`, the source's reader: a `state:` version)
    already kept this item, and it waits or became work: one closed with none leaves the other
    to keep it."""
    reader = "LIKE" if by_reader else "NOT LIKE"
    return (
        database.execute(
            "SELECT 1 FROM proactive_observations WHERE source=? AND connection_id=? AND resource=?"
            f" AND version {reader} 'state:%' AND (stage IN {WAKE_UPS.sql('unadmitted')}"
            " OR task_id IS NOT NULL) LIMIT 1",
            (source, connection_id, resource),
        ).fetchone()
        is not None
    )


def started_by(database: sqlite3.Connection, task_id: str) -> tuple[str, str, str] | None:
    """The source, connection and item of the change whose work this task is; None for other
    work."""
    row = database.execute(
        "SELECT source, connection_id, resource FROM proactive_observations WHERE task_id = ?"
        " ORDER BY received_at LIMIT 1",
        (task_id,),
    ).fetchone()
    return (str(row[0]), str(row[1]), str(row[2])) if row else None


def newest_slack_message(
    database: sqlite3.Connection, connection_id: str, channel_id: str
) -> str | None:
    """The newest Slack message Atlas was told of in the DM `channel_id` that someone other than
    the user wrote, by the message's own Slack time, as `<channel>:<ts>`: what a message there
    answers. The user's own, a send of Atlas's among them, answers nothing; an edit heard later
    keeps its message's time, so it is no newer message. None when Atlas was told of none there."""
    row = database.execute(
        "SELECT json_extract(context_json,'$.message_ts') AS ts FROM proactive_observations"
        " WHERE source='slack.thread' AND connection_id=? AND resource>=? AND resource<?"
        " AND json_extract(context_json,'$.from_user') IS NOT 1 AND ts IS NOT NULL"
        " ORDER BY CAST(ts AS REAL) DESC LIMIT 1",
        # Every resource in the conversation: its id, then ":" (and ";" right after ":").
        (connection_id, channel_id + ":", channel_id + ";"),
    ).fetchone()
    return f"{channel_id}:{row[0]}" if row else None


def sender_of(database: sqlite3.Connection, task_id: str) -> tuple[str, str | None] | None:
    """The source of the change whose work `task_id` is, and who wrote its message in words
    ("Dana (dana@globex.com)") when the message names a sender; None for other work."""
    row = database.execute(
        "SELECT source,json_extract(context_json,'$.message.sender.name'),"
        "json_extract(context_json,'$.message.sender.address') FROM proactive_observations"
        " WHERE task_id=? ORDER BY received_at LIMIT 1",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    name, address = (str(part).strip() if part else "" for part in row[1:])
    who = f"{name} ({address})" if name and address and name != address else name or address
    return str(row[0]), who or None


@dataclass(frozen=True)
class KeptMail:
    """An email a mail reader kept as an Observation, and what became of it so far: why it never
    became work, or why it waits and since when."""

    id: str
    source: str
    resource: str
    received_at: float
    subject: str
    sender: str
    admitted: bool
    task_id: str | None
    closed_reason: str | None = None
    waiting_reason: str | None = None
    waiting_since: float | None = None


# Each kind of source an Admin asks about, as `atlas trace why --source` names it.
SOURCES_OF: dict[str, tuple[str, ...]] = {
    "mail": ("mail.changed", "graph.mail"),
    "slack": ("slack.thread",),
    "linear": ("linear.issue",),
    "calendar": ("google.calendar", "graph.calendar"),
    "drive": ("google.drive", "graph.drive"),
    "teams": ("graph.teams", "graph.transcripts"),
    "webhook": ("custom.webhook",),
    "round": ("atlas.round",),
    "check": ("atlas.check",),
}


def kept_mail(
    database: sqlite3.Connection,
    *,
    sender: str | None = None,
    subject: str | None = None,
    message: str | None = None,
    since: float | None = None,
) -> list[KeptMail]:
    """The emails kept whose sender or subject holds the words given (any case), or whose provider
    id is `message`, newest first."""
    return kept(
        database,
        sources=SOURCES_OF["mail"],
        sender=sender,
        words=subject,
        item=message,
        since=since,
    )


def kept(
    database: sqlite3.Connection,
    *,
    sources: tuple[str, ...] | None = None,
    sender: str | None = None,
    words: str | None = None,
    item: str | None = None,
    since: float | None = None,
) -> list[KeptMail]:
    """The changes kept as Observations of these sources (all, with None) matching what is given,
    newest first: a sender's address or subject words (an email's, kept 90 days), words anywhere
    in what was kept of it (other sources' words go after a day), or the item's id."""
    clauses = ["1"]
    args: list[object] = []
    if sources:
        clauses.append(f"source IN ({','.join('?' * len(sources))})")
        args += list(sources)
    if sender:
        clauses.append("lower(json_extract(context_json, '$.message.sender.address')) LIKE ?")
        args.append(f"%{sender.lower()}%")
    if words:
        clauses.append(
            "(lower(json_extract(context_json, '$.message.subject')) LIKE ?"
            " OR (source NOT IN ('mail.changed', 'graph.mail') AND lower(context_json) LIKE ?))"
        )
        args += [f"%{words.lower()}%", f"%{words.lower()}%"]
    if item:
        clauses.append("(resource = ? OR resource LIKE ? OR resource LIKE ?)")
        args += [item, f"%/{item}", f"%:{item}"]
    if since is not None:
        clauses.append("occurred_at >= ?")
        args.append(since)
    rows = database.execute(
        "SELECT id, source, resource, received_at,"
        " coalesce(json_extract(context_json, '$.message.subject'), ''),"
        " coalesce(json_extract(context_json, '$.message.sender.address'), ''),"
        f" stage IN {WAKE_UPS.sql('handled')}, task_id,"
        " closed_reason, waiting_reason, waiting_since"
        f" FROM proactive_observations WHERE {' AND '.join(clauses)}"
        " ORDER BY occurred_at DESC LIMIT 200",
        args,
    ).fetchall()
    return [
        KeptMail(row[0], row[1], row[2], row[3], row[4], row[5], bool(row[6]), *row[7:])
        for row in rows
    ]


def _message_reference(context: dict[str, object]) -> dict[str, object]:
    message = context.get("message")
    return {
        "thread_id": cast(dict[str, object], message).get("thread_id")
        if isinstance(message, dict)
        else None
    }


FORGETTING = (
    Step(
        "observations", Phase.AFTER_THE_SESSIONS, lambda forgetting: forget_all(forgetting.database)
    ),
)
