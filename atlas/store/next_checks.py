"""An Open item's Next check, the one record of when Atlas looks at the item again
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md): the items whose Next check came due,
the Wake-up inbox row each firing is (source `atlas.check`, one per item and check time), whether
it still holds when its Wake-up starts, what its first message says of the item, and how the
Wake-up's end moves the item's Next check: a quiet end clears it, a failure tries again later
(15 minutes doubling, at most a day, never past the goal's end date) and, once it repeats, gives
the item one stuck card (`failed_again`), and an end date passed
stops following the item. The user's Stop on it pauses the item; Resume and Bring back set it to
now; a yes of the user's that didn't go makes the next move Atlas's (`atlas_moves_next`). A check
of the release before (a check routine's run still in flight) ends the same way."""

import json
import sqlite3

from atlas import config
from atlas.store import (
    connections,
    execution_cards,
    next_check_authority,
    open_item_cards,
    open_items,
    open_items_file,
    round_started,
    round_wake_ups,
    routine_automation,
    routine_states,
    stuck_cards,
    stuck_needs,
    tasks,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import ROUTINE_AUTOMATION, TASKS
from atlas.store.observations import Observation

SOURCE = "atlas.check"
# The most of a reason a check keeps (`open_items` allows 300 characters).
_REASON_CHARS = 300
# Next checks at work at once: a quarter of the places for work at once (`execution.active_tasks`,
# 8 unless config.yaml says otherwise), so checks that come due together (first discovery's items
# share a default deadline; the catch-up after downtime) never fill the places the user's message
# needs.
_SHARE = 4
# A failed check tries again after 15 minutes, doubling, at most a day.
_FIRST_RETRY = 900
_LONGEST_RETRY = 86400
_ENDED = "The inherited goal horizon has ended."
# The key of the one stuck card an item's checks raise once their failure repeats.
STUCK = "check:"


def due(database: sqlite3.Connection, now: float) -> list[open_items.Item]:
    """Every open, followed Open item whose Next check has come, the longest overdue first."""
    return _items(
        database,
        "SELECT id FROM open_items WHERE status='open' AND monitoring='active' "
        "AND check_at IS NOT NULL AND check_at<=? "
        "AND (check_ends_at IS NULL OR check_ends_at>?) ORDER BY check_at,id",
        (now, now),
    )


def room(database: sqlite3.Connection) -> int:
    """How many more Next checks may start now: their share of the places for work at once (at
    least one) less the checks running or waiting for a place."""
    share = max(1, config.execution_policy().active_tasks // _SHARE)
    going = database.execute(
        "SELECT COUNT(*) FROM tasks t JOIN execution_cards c ON c.task_id=t.id "
        f"WHERE c.origin_kind='check' AND t.status IN {TASKS.sql('going')}"
    ).fetchone()[0]
    return max(0, share - going)


def observation(item: open_items.Item, now: float) -> Observation:
    """The firing of the item's Next check as its Wake-up inbox row: one per item and check time,
    so writing it twice writes it once. Its thread is the item's first source, which a Wake-up on
    that same record waits for at pickup, or is waited for by (`open_item_runs`)."""
    assert item.check_at is not None
    connection_id, thread = round_wake_ups.thread_of(item, [])
    return Observation(
        SOURCE,
        connection_id,
        thread,
        f"{item.id}:{item.check_at}",
        now,
        {
            "item": item.id,
            "item_text": item.text,
            "check_at": item.check_at,
            "why": item.check_reason,
        },
        "check",
    )


def current(database: sqlite3.Connection, found: Observation) -> bool:
    """Whether the Next check a row fired for still stands as its Wake-up starts."""
    return no_longer_due(database, found) is None


def no_longer_due(database: sqlite3.Connection, found: Observation) -> str | None:
    """Why a row's Wake-up has nothing to do now: its item closed or no longer followed, or its
    Next check moved since by other work on the item (which set another or none); None while it
    stands, or while the Next check is the one the row's own work set or cleared, which carries on
    past it (a run that waited on a busy model, its helpers or the user, or lost its engine)."""
    item = open_items.get(database, str(found.context.get("item", "")))
    if item is None or item.status != "open":
        return "its Open item was closed"
    if item.monitoring != "active":
        return f"its Open item's tracking was {item.monitoring}"
    if item.check_at != found.context.get("check_at") and not _set_by_its_own_work(
        database, item, found
    ):
        return "its Open item's Next check changed since"
    return None


def _set_by_its_own_work(
    database: sqlite3.Connection, item: open_items.Item, found: Observation
) -> bool:
    """Whether the item's Next check as it stands now was written by the work the row `found` was
    admitted to (or a helper of it), a Next check it cleared ("waits for news") among them."""
    row = database.execute(
        "SELECT task_id FROM proactive_observations WHERE source=? AND version=?",
        (SOURCE, found.version),
    ).fetchone()
    if row is None or not row[0]:
        return False
    writer = _writer_of(database, item.id, item.check_at)
    return writer is not None and writer == row[0]


def _writer_of(
    database: sqlite3.Connection, item_id: str, check_at: object, *, until: float | None = None
) -> str | None:
    """The root task whose work wrote the first of the item's latest revisions in a row (those
    written by `until`, with it) that held `check_at`; None when the user wrote it (Resume, Try
    again) or its writer is gone."""
    held: list[str] = []
    for writer_id, held_at in database.execute(
        "SELECT task_id,json_extract(snapshot_json,'$.check_at') FROM open_item_history "
        "WHERE item_id=? AND at<=? ORDER BY revision DESC",
        (item_id, until if until is not None else float("inf")),
    ):
        if held_at == check_at:
            held.append(str(writer_id or ""))
        elif held:
            break
    writer = tasks.find(database, held[-1]) if held and held[-1] else None
    return tasks.root(database, writer).id if writer else None


def context(
    database: sqlite3.Connection, item_id: str, *, now: float, unsourced: str = "none recorded"
) -> str:
    """The lines a check's first message carries about its Open item: the item, why this check
    runs (its Next check's reason), its sources (each source, its account and resource, or
    `unsourced` when it names none) and its live cards at `now` (`open_item_cards.line`); "" for
    no such item."""
    item = open_items.get(database, item_id)
    if item is None:
        return ""
    refs = json.loads(item.sources_json or "[]")
    sources = "; ".join(_source(database, ref) for ref in refs) or unsourced
    why = f" It runs because: {sentence(item.check_reason)}" if item.check_reason else ""
    said = f"This run follows up Open item {item.id}.{why} Its sources: {sources}"
    cards = open_item_cards.line(database, item.id, now=now)
    return said + ("\n" + cards if cards else "")


def sentence(words: str) -> str:
    """`words` trimmed and ending as a sentence: a full stop added unless they end in one, a
    question or exclamation mark, or an ellipsis."""
    said = words.strip()
    return said if said.endswith((".", "!", "?", "…")) else f"{said}."


def set_by(database: sqlite3.Connection, task_id: str) -> tuple[str, str | None] | None:
    """The Open item the Next check whose Wake-up `task_id` is checks, and the root task whose
    work set that Next check: the writer of the first of the item's revisions in a row, up to the
    latest written by the firing, that held the check time the row fired for. None for the setter
    when the user set it (Resume, Try again) or its writer is gone; None for any other task."""
    row = database.execute(
        "SELECT context_json,received_at FROM proactive_observations WHERE task_id=? AND source=? "
        "ORDER BY received_at LIMIT 1",
        (task_id, SOURCE),
    ).fetchone()
    if row is None:
        return None
    fired = json.loads(row[0] or "{}")
    item_id = str(fired.get("item", ""))
    return item_id, _writer_of(database, item_id, fired.get("check_at"), until=row[1])


def _source(database: sqlite3.Connection, ref: dict[str, str]) -> str:
    """One source as `mail.thread on dana@acme.com (Google), connection_id c1: thread-7`; one
    Atlas keeps itself as `Rolodex page companies/acme.md` or `<kind> <id>`."""
    connection_id = ref.get("connection_id", "")
    if connection_id == open_items_file.OWN:
        kind = "Rolodex page" if ref.get("source") == "rolodex" else ref.get("source", "")
        return f"{kind} {ref.get('resource', '')}"
    found = connections.find_connection(database, connection_id) if connection_id else None
    account = (
        f"{found.address} ({connections.PROVIDER_NAMES.get(found.provider, found.provider)}), "
        f"connection_id {connection_id}"
        if found
        else f"connection_id {connection_id}"
    )
    return f"{ref.get('source', '')} on {account}: {ref.get('resource', '')}"


def end_passed(database: sqlite3.Connection, now: float) -> None:
    """Every open, followed item whose goal's end date has passed stops being checked, the user
    told on a card of its own (`_deadline_passed`); the item stays pending."""
    for item in _items(
        database,
        "SELECT id FROM open_items WHERE status='open' AND monitoring='active' "
        "AND check_ends_at<=? ORDER BY check_ends_at,id",
        (now,),
    ):
        with transaction(database):
            _end(database, item, item.origin_task_id or "", now)


def completed(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """A check that ended with no later Next check written leaves the item waiting for news,
    never "tomorrow" (.scratch/proactivity/spec.md: 61 items were re-checked every morning). A
    check that ended takes away the stuck card its item's failing checks raised."""
    _rearm(database, task_id, now, failed=False)
    if (item := _item_of(database, task_id)) is not None:
        stuck_cards.withdraw(database, STUCK + item.id)


def failed(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """A check that failed tries again later, backing off to at most a day; the item stays
    open. True when the item's Next check will run it again, so the failure needs no card: its
    retry is the next step, and nothing waits on the user."""
    _rearm(database, task_id, now, failed=True)
    item = _item_of(database, task_id)
    return (
        item is not None
        and item.status == "open"
        and item.monitoring == "active"
        and _later(database, task_id, item, now)
    )


def _later(database: sqlite3.Connection, task_id: str, item: open_items.Item, now: float) -> bool:
    """Whether the item has a Next check after the one the check `task_id` ran for: one later
    than now, or one written since its row fired (by its own run or other work) that came due
    while it ran, which its own row starts. A check of the release before, with no row, has only
    the first."""
    if item.check_at is None:
        return False
    if item.check_at > now:
        return True
    row = database.execute(
        "SELECT json_extract(context_json,'$.check_at') FROM proactive_observations "
        "WHERE task_id=? AND source=? ORDER BY received_at DESC LIMIT 1",
        (task_id, SOURCE),
    ).fetchone()
    return row is not None and row[0] is not None and item.check_at != row[0]


def failed_again(database: sqlite3.Connection, task_id: str, result: str, now: float) -> None:
    """A check that failed and will try again tells the user only when the failure repeats, as a
    routine's run that runs again does (`routines.fails_quietly`): once the check before it failed
    too, its item gets one stuck card with Try again, and no other while that one stays."""
    item = _item_of(database, task_id)
    if (
        item is None
        or _failures(database, item.id) < 2
        or stuck_cards.raised(database, STUCK + item.id)
    ):
        return
    stuck_cards.raise_card(
        database,
        key=STUCK + item.id,
        title="A check that keeps failing",
        reason=_could_not_check(item, result),
        now=now,
        open_item_id=item.id,
    )


def _could_not_check(item: open_items.Item, result: str) -> str:
    """The stuck card's need line: what Atlas couldn't do and why, in one plain sentence."""
    why = result.strip().split(". ")[0].rstrip(".")
    said = [
        f"Atlas couldn't check on “{item.text.rstrip('.')}” twice in a row: {why}.",
        f"Atlas couldn't check on this item twice in a row: {why}.",
    ]
    return next(
        (line for line in said if why and stuck_needs.refusal(line, "try_again", None) is None),
        "Atlas couldn't check on this item twice in a row.",
    )


def dismissed(database: sqlite3.Connection, task_ids: list[str], now: float) -> None:
    """The user dismissed a card whose work included these runs: a check among them ends as one
    that wrote no later Next check does, its item followed again at the next news."""
    for task_id in task_ids:
        _rearm(database, task_id, now, failed=False)


def stopped_by_user(database: sqlite3.Connection, task_ids: list[str], now: float) -> None:
    """The user's Stop on a check pauses its item with that reason; the item stays pending and no
    later check or change resumes it without the user's word."""
    with transaction(database):
        for task_id in task_ids:
            item = _item_of(database, task_id)
            if item is None or item.status != "open" or item.monitoring != "active":
                continue
            open_items.change(
                database,
                item.id,
                item.revision,
                {
                    "monitoring": "paused",
                    "inactive_reason": "The user stopped its check; follow it again only when "
                    "the user asks.",
                    "check_at": None,
                },
                evidence="The user stopped the check; the outcome remains pending.",
                task_id=task_id,
                now=now,
            )
            for routine_id in _old_routines(database, item.id):
                routine_states.hold(database, routine_id, "paused")


def stopped_with(database: sqlite3.Connection, task_ids: list[str], now: float) -> None:
    """In the caller's transaction: the user stopped this work, so the open items it began, whose
    checks finish it, or whose Comeback it is, are no longer followed; only the user resumes
    them."""
    from atlas.store import comebacks

    if not task_ids:
        return
    came_back = [item for each in task_ids if (item := comebacks.item_of(database, each))]
    marks = ",".join("?" * len(task_ids))
    items = ",".join("?" * len(came_back))
    for item in _items(
        database,
        "SELECT id FROM open_items WHERE status='open' AND monitoring='active' "
        f"AND (origin_task_id IN ({marks}) OR check_continues_task_id IN ({marks}) "
        f"OR id IN ({items})) ORDER BY id",
        (*task_ids, *task_ids, *came_back),
    ):
        open_items.change(
            database,
            item.id,
            item.revision,
            {
                "monitoring": "stopped",
                "inactive_reason": "The owning goal was stopped.",
                "check_at": None,
            },
            evidence="An explicit control on the owning goal fenced its automatic continuation.",
            task_id=item.origin_task_id or "",
            now=now,
        )


def run_now(database: sqlite3.Connection, item_id: str, reason: str, now: float) -> None:
    """The item's Next check is now, saying `reason`, which its check reads. ValueError, changing
    nothing, when the item is closed or its tracking is paused or stopped (only the user resumes
    it)."""
    item = open_items.get(database, item_id)
    if item is None or item.status != "open":
        raise ValueError("Its Open item is closed, so there's nothing to look at again.")
    if item.monitoring != "active":
        raise ValueError(
            f"Tracking of its Open item is {item.monitoring}: resume it first, and Atlas looks "
            "again."
        )
    _look_now(database, item, {}, reason, "The user asked Atlas to look again.", now)


def atlas_moves_next(
    database: sqlite3.Connection, item_id: str, at: float, reason: str, evidence: str, now: float
) -> None:
    """The item's next move is Atlas's: it waits on Atlas, and its Next check is at `at` saying
    `reason`, unless one comes sooner, never past its goal's end date (halfway there instead), so
    the check carries the work on. A time ahead outlasts the end of a check running now, which
    clears only a check already due (`_rearm`). Nothing for an item closed, paused or stopped:
    only the user follows it again."""
    item = open_items.get(database, item_id)
    if item is None or item.status != "open" or item.monitoring != "active":
        return
    kept = next_check_authority.of(database, item.id)
    ends = kept.ends_at if kept else None
    if ends is not None:
        if now >= ends:
            return
        at = min(at, now + (ends - now) / 2)
    values: dict[str, object] = {"waiting_on": "atlas"}
    if item.check_at is None or not now < item.check_at <= at:
        values |= {"check_at": at, "check_reason": reason[:_REASON_CHARS]}
    elif item.waiting_on == "atlas":
        return
    open_items.change(
        database, item.id, item.revision, values, evidence=evidence, task_id="", now=now
    )


def resume(database: sqlite3.Connection, item_id: str, now: float) -> None:
    """The user's Resume on an item they paused or stopped, or that Atlas paused when its goal's
    end date passed: it is followed again, past that end date too, and checked now. ValueError,
    changing nothing, when it is closed or already followed."""
    item = open_items.get(database, item_id)
    if item is None or item.status != "open":
        raise ValueError("Its Open item is closed, so there's nothing to resume.")
    if item.monitoring == "active":
        raise ValueError("Atlas is already following this.")
    with transaction(database):
        next_check_authority.lift_end(database, item.id, now)
        # The release before reads the check routine's goal to keep the item in step with it.
        for routine_id in _old_routines(database, item.id):
            routine_automation.restart_outcome(database, routine_id)
            ROUTINE_AUTOMATION.move(
                database, routine_id, "active", sources=ROUTINE_AUTOMATION.group("held")
            )
            database.execute(
                "UPDATE routines SET ends_at=NULL WHERE id=? AND ends_at<=?", (routine_id, now)
            )
        _look_now(
            database,
            item,
            {"monitoring": "active", "inactive_reason": ""},
            "The user resumed tracking it.",
            "The user pressed Resume on its card.",
            now,
        )


def _look_now(
    database: sqlite3.Connection,
    item: open_items.Item,
    values: dict[str, object],
    reason: str,
    evidence: str,
    now: float,
) -> None:
    """The user's press brings the item's check to now, and makes its checks theirs
    (`round_started.item_taken`)."""
    open_items.change(
        database,
        item.id,
        item.revision,
        {**values, "check_at": now, "check_reason": reason[:_REASON_CHARS]},
        evidence=evidence,
        task_id="",
        now=now,
    )
    round_started.item_taken(database, item.id)


def _rearm(database: sqlite3.Connection, task_id: str, now: float, *, failed: bool) -> None:
    item = _item_of(database, task_id)
    if item is None or item.status != "open" or item.monitoring != "active":
        return
    if _later(database, task_id, item, now):
        return
    kept = next_check_authority.of(database, item.id)
    ends = kept.ends_at if kept else None
    with transaction(database):
        if ends is not None and now >= ends:
            _end(database, item, task_id, now)
        elif failed:
            delay = min(_LONGEST_RETRY, _FIRST_RETRY * 2 ** (_failures(database, item.id) - 1))
            later = now + min(delay, (ends - now) / 2) if ends is not None else now + delay
            open_items.change(
                database,
                item.id,
                item.revision,
                {"check_at": later, "check_reason": "the last check failed; trying again"},
                evidence="The private check failed before verifying the outcome; retry it later.",
                task_id=task_id,
                now=now,
            )
        else:
            open_items.change(
                database,
                item.id,
                item.revision,
                {"check_at": None, "check_reason": "the last check left no reason to look again"},
                evidence="The private check finished without resolving the outcome or a reason "
                "to look again; the item waits for news.",
                task_id=task_id,
                now=now,
            )


def _end(database: sqlite3.Connection, item: open_items.Item, task_id: str, now: float) -> None:
    """In the caller's transaction: the goal's end date passed, so the item is no longer checked
    and the user is told; it stays pending."""
    open_items.change(
        database,
        item.id,
        item.revision,
        {"monitoring": "paused", "inactive_reason": _ENDED, "check_at": None},
        evidence="The goal deadline prevents further automatic checks; the outcome remains "
        "pending.",
        task_id=task_id,
        now=now,
    )
    deadline_passed(database, item, task_id, now)


def deadline_passed(
    database: sqlite3.Connection, item: open_items.Item, task_id: str, now: float
) -> None:
    """An outcome whose deadline passed undone stops being checked; the user is told on the
    check's card, or on a card of its own (whose Try again runs Atlas on it) when no Atlas card
    owns the work or the check's own work can't be carried on."""
    reason = (
        f"Atlas stopped checking on “{item.text}”: its deadline passed and it isn't done yet."
        " Check on it yourself, or ask Atlas to keep following it."
    )
    card = execution_cards.owning_card(database, task_id, discussions=False)
    if (
        card is None
        or not stuck_cards.carries_on(database, card)
        or not stuck_cards.stuck(database, task_id, reason, now=now)
    ):
        stuck_cards.raise_card(
            database,
            key="open-item:" + item.id,
            title="An outcome past its deadline",
            reason=reason,
            now=now,
            open_item_id=item.id,
        )


def _item_of(database: sqlite3.Connection, task_id: str) -> open_items.Item | None:
    """The Open item a check's own run checks: its card's task (a check routine's of the release
    before among them), or the task its row was admitted to (a Comeback's chat turn); None for any
    other task."""
    row = database.execute(
        "SELECT COALESCE(c.open_item_id,k.item_id) FROM execution_cards c "
        "LEFT JOIN open_item_checks k ON k.routine_id=c.routine_id "
        "WHERE c.task_id=? AND c.origin_kind='check' "
        "UNION ALL SELECT json_extract(context_json,'$.item') FROM proactive_observations "
        "WHERE task_id=? AND source=?",
        (task_id, task_id, SOURCE),
    ).fetchone()
    return open_items.get(database, row[0]) if row and row[0] else None


def _failures(database: sqlite3.Connection, item_id: str) -> int:
    """How many of the item's latest checks (Wake-ups and Comebacks) failed in a row, at least
    one."""
    statuses = [
        row[0]
        for row in database.execute(
            "SELECT status FROM tasks WHERE id IN (SELECT task_id FROM execution_cards "
            "WHERE origin_kind='check' AND open_item_id=? UNION SELECT task_id FROM "
            "proactive_observations WHERE source=? AND json_extract(context_json,'$.item')=?) "
            "ORDER BY created_at DESC,rowid DESC LIMIT 8",
            (item_id, SOURCE, item_id),
        )
    ]
    return max(
        1, next((n for n, status in enumerate(statuses) if status != "failed"), len(statuses))
    )


def _old_routines(database: sqlite3.Connection, item_id: str) -> list[str]:
    """The item's check routine of the release before, kept switched off until a later release
    deletes it."""
    return [
        str(row[0])
        for row in database.execute(
            "SELECT routine_id FROM open_item_checks WHERE item_id=?", (item_id,)
        )
    ]


def _items(
    database: sqlite3.Connection, sql: str, args: tuple[object, ...]
) -> list[open_items.Item]:
    return [
        item
        for (identifier,) in database.execute(sql, args).fetchall()
        if (item := open_items.get(database, identifier)) is not None
    ]
