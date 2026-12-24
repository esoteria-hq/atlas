"""Each action Auto Review blocked, or couldn't review, kept beside the Trace's record of that
review: the call, the reviewer's reason and suggested rule, the Auto Review
card Atlas's retry made for it, and what the user did with that card (allowed once, always
allowed, denied). A retry asking for approval finds its block here; an allowed Auto Review card
lasts the turn, letting the task's later calls of the same
tool, account and effect go unreviewed until the user's next message; and a denied action stays
refused until the user's next message in its chat. A call the floor holds on its Auto Review card
is kept here too, with no review (`held_by_floor`), so its card's Allow works as any other's."""

import json
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

from atlas.store.db import transaction
from atlas.tool_names import old_names

type JsonObject = dict[str, Any]
type Decision = Literal["allowed_once", "always_allowed", "denied"]

_RETRIED = frozenset(
    {
        "Task",
        "MessageSubagent",
        "UpdateRoutine",
        "routine_schedule",
        "routine_manage",
        "UpdateSkill",
    }
)
RETRIED_IN_ITS_RUN = _RETRIED | frozenset(old for tool in _RETRIED for old in old_names(tool))

RETRIED_IN_ITS_RUN_KEY = "in_run"
_RETRIED_IN_RUN = (
    f"(b.tool IN ({', '.join(repr(tool) for tool in sorted(RETRIED_IN_ITS_RUN))}) OR EXISTS ("
    " SELECT 1 FROM approvals ra WHERE ra.id = b.card_id"
    f" AND json_extract(ra.payload, '$.{RETRIED_IN_ITS_RUN_KEY}') = 1))"
)

FLOOR_HELD = "FLOOR_HELD"

_COLUMNS = (
    "id, session_id, task_id, tool, arguments, reason, proposed_allow_rule, verdict,"
    " review_failed, review_id, run_id, card_id, decision, site"
)


@dataclass(frozen=True)
class Block:
    id: str
    session_id: str
    task_id: str
    tool: str
    arguments: str
    reason: str
    proposed_allow_rule: str | None
    verdict: JsonObject
    review_failed: bool
    review_id: str
    run_id: str | None
    card_id: str | None
    decision: Decision | None
    site: str | None = None


def canonical(arguments: JsonObject) -> str:
    """The one spelling two calls share when they are the same call."""
    return json.dumps(arguments, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def record(
    database: sqlite3.Connection,
    *,
    session_id: str,
    task_id: str,
    tool: str,
    arguments: JsonObject,
    account: str | None,
    effect: str,
    site: str | None,
    reason: str,
    proposed_allow_rule: str | None,
    verdict: JsonObject,
    review_failed: bool,
    review_id: str,
    run_id: str | None,
    now: float,
) -> Block:
    block_id = uuid.uuid4().hex
    with transaction(database):
        database.execute(
            "INSERT INTO auto_review_blocks (id, session_id, task_id, tool, arguments, account,"
            " effect, site, reason, proposed_allow_rule, verdict, review_failed, review_id, run_id,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                block_id,
                session_id,
                task_id,
                tool,
                canonical(arguments),
                account,
                effect,
                site,
                reason,
                proposed_allow_rule,
                json.dumps(verdict, ensure_ascii=False),
                int(review_failed),
                review_id,
                run_id,
                now,
            ),
        )
    found = _find(database, "id = ?", (block_id,))
    assert found is not None
    return found


def held_by_floor(
    database: sqlite3.Connection,
    *,
    session_id: str,
    task_id: str,
    tool: str,
    arguments: JsonObject,
    account: str | None,
    effect: str,
    reason: str,
    now: float,
) -> Block:
    """Kept with no review's record (`review_id` empty) and verdict `FLOOR_HELD`, so it counts as
    no review of Auto Review's."""
    return record(
        database,
        session_id=session_id,
        task_id=task_id,
        tool=tool,
        arguments=arguments,
        account=account,
        effect=effect,
        site=None,
        reason=reason,
        proposed_allow_rule=None,
        verdict={"decision": FLOOR_HELD, "reason": reason},
        review_failed=False,
        review_id="",
        run_id=None,
        now=now,
    )


def awaiting_retry(
    database: sqlite3.Connection, task_id: str, tool: str, arguments: JsonObject
) -> Block | None:
    """The task's latest real block of exactly this call with no card yet and not cleared by a
    passing second review; None when the call changed since."""
    return _find(
        database,
        f"task_id = ? AND tool IN {_NAMED} AND arguments = ? AND card_id IS NULL"
        " AND review_failed = 0 AND COALESCE(json_extract(verdict, '$.retry_cleared'), 0) = 0"
        " ORDER BY created_at DESC, rowid DESC",
        (task_id, _names(tool), canonical(arguments)),
    )


def clear_awaiting_retry(database: sqlite3.Connection, block_id: str) -> None:
    """Mark an uncarded block as resolved after a retry's second review allowed the call."""
    with transaction(database):
        database.execute(
            "UPDATE auto_review_blocks SET verdict = json_set(verdict, '$.retry_cleared', 1)"
            " WHERE id = ? AND card_id IS NULL",
            (block_id,),
        )


@dataclass(frozen=True)
class BlockRefresh:
    reason: str
    proposed_allow_rule: str | None
    verdict: JsonObject
    review_id: str
    run_id: str | None
    now: float


def refresh(database: sqlite3.Connection, block_id: str, update: BlockRefresh) -> Block:
    """Update an uncarded block with the latest retry review's block details before carding it."""
    with transaction(database):
        database.execute(
            "UPDATE auto_review_blocks SET reason = ?, proposed_allow_rule = ?, verdict = ?,"
            " review_failed = 0, review_id = ?, run_id = ?, created_at = ? WHERE id = ?",
            (
                update.reason,
                update.proposed_allow_rule,
                json.dumps(update.verdict, ensure_ascii=False),
                update.review_id,
                update.run_id,
                update.now,
                block_id,
            ),
        )
    found = _find(database, "id = ?", (block_id,))
    assert found is not None
    return found


def blocked_before(
    database: sqlite3.Connection, block: Block, tool: str, arguments: JsonObject
) -> bool:
    return (
        _find(
            database,
            f"session_id = ? AND id != ? AND tool IN {_NAMED} AND arguments = ?",
            (block.session_id, block.id, _names(tool), canonical(arguments)),
        )
        is not None
    )


def carded(database: sqlite3.Connection, block_id: str, card_id: str) -> None:
    with transaction(database):
        database.execute(
            "UPDATE auto_review_blocks SET card_id = ? WHERE id = ?", (card_id, block_id)
        )


def of_card(database: sqlite3.Connection, card_id: str) -> Block | None:
    return _find(database, "card_id = ?", (card_id,))


def of_cards(database: sqlite3.Connection, card_ids: Sequence[str]) -> dict[str, Block]:
    """First block for each card_id in `card_ids` that has one, matching `of_card`."""
    unique = sorted(set(card_ids))
    found: dict[str, Block] = {}
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ",".join("?" * len(chunk))
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM auto_review_blocks WHERE card_id IN ({marks}) ORDER BY rowid",
            chunk,
        ):
            block = _block(row)
            if block.card_id is not None:
                found.setdefault(block.card_id, block)
    return found


def decided(database: sqlite3.Connection, card_id: str, decision: Decision, *, now: float) -> None:
    """A denial holds in the card's chat until the user's next message there."""
    with transaction(database):
        database.execute(
            "UPDATE auto_review_blocks SET decision = ?, decided_at = ?, heard_through = ("
            " SELECT COALESCE(MAX(m.id), 0) FROM messages m"
            " WHERE m.session_id = auto_review_blocks.session_id)"
            " WHERE card_id = ? AND decision IS NULL",
            (decision, now, card_id),
        )


def retried_in_run_sql() -> str:
    """SQL over a block aliased `b`."""
    return _RETRIED_IN_RUN


def use_allowance(
    database: sqlite3.Connection, task_id: str, tool: str, arguments: JsonObject, *, now: float
) -> bool:
    """True uses the allowance, so it covers one call."""
    with transaction(database):
        used = database.execute(
            "UPDATE auto_review_blocks SET allowance_used_at = ? WHERE id = ("
            f" SELECT b.id FROM auto_review_blocks b WHERE b.task_id = ? AND b.tool IN {_NAMED}"
            " AND b.arguments = ? AND b.decision IN ('allowed_once', 'always_allowed')"
            f" AND b.allowance_used_at IS NULL AND {_RETRIED_IN_RUN}"
            " ORDER BY b.decided_at LIMIT 1)",
            (now, task_id, _names(tool), canonical(arguments)),
        ).rowcount
    return used > 0


def restore_allowance(
    database: sqlite3.Connection, task_id: str, tool: str, arguments: JsonObject
) -> bool:
    """Return a consumed one-call allowance when the allowed call failed without acting."""
    with transaction(database):
        restored = database.execute(
            "UPDATE auto_review_blocks SET allowance_used_at = NULL WHERE id = ("
            f" SELECT b.id FROM auto_review_blocks b WHERE b.task_id = ? AND b.tool IN {_NAMED}"
            " AND b.arguments = ? AND b.decision IN ('allowed_once', 'always_allowed')"
            f" AND b.allowance_used_at IS NOT NULL AND {_RETRIED_IN_RUN}"
            " ORDER BY b.allowance_used_at DESC LIMIT 1)",
            (task_id, _names(tool), canonical(arguments)),
        ).rowcount
    return restored > 0


_ALLOWED_THIS_TURN = (
    "b.decision IN ('allowed_once', 'always_allowed') AND b.effect IS NOT NULL"
    " AND EXISTS (SELECT 1 FROM approvals a WHERE a.id = b.card_id"
    " AND a.kind = 'auto_review.action') AND NOT EXISTS ("
    " SELECT 1 FROM messages m WHERE m.session_id = b.session_id AND m.role = 'user'"
    " AND m.id > b.heard_through"
    " AND COALESCE(json_extract(m.display_metadata, '$.from_atlas'), 0) = 0)"
)


def allowed_this_turn(
    database: sqlite3.Connection,
    task_id: str,
    tool: str,
    account: str | None,
    effect: str,
    site: str | None,
) -> bool:
    """Allow once lasts the turn (for a background run, until that run ends). Only an Auto Review
    card's Allow counts; a draft card the user sent allows that message alone."""
    row = database.execute(
        f"SELECT 1 FROM auto_review_blocks b WHERE b.task_id = ? AND b.tool IN {_NAMED}"
        f" AND b.account IS ? AND b.effect = ? AND b.site IS ? AND {_ALLOWED_THIS_TURN} LIMIT 1",
        (task_id, _names(tool), account, effect, site),
    ).fetchone()
    return row is not None


def paired_shell_allowed_this_turn(
    database: sqlite3.Connection,
    task_id: str,
    path: str,
) -> bool:
    """Whether the user already allowed a Shell card in this turn whose command references `path`
    (prevents double-escalating paired WriteFile + Shell actions on ordinary workspace files)."""
    cleaned = path.strip()
    if not cleaned:
        return False
    basename = cleaned.replace("\\", "/").rsplit("/", 1)[-1]
    rows = database.execute(
        f"SELECT b.arguments FROM auto_review_blocks b WHERE b.task_id = ? AND b.tool IN {_NAMED}"
        f" AND {_ALLOWED_THIS_TURN}",
        (task_id, _names("Shell")),
    ).fetchall()
    for (raw_args,) in rows:
        try:
            loaded: object = json.loads(raw_args)
        except ValueError:
            continue
        if not isinstance(loaded, dict):
            continue
        command: object = cast(JsonObject, loaded).get("command")
        if not isinstance(command, str):
            continue
        if cleaned in command or (len(basename) >= 4 and basename in command):
            return True
    return False


def allowed_write_paths_this_turn(database: sqlite3.Connection, task_id: str) -> list[str]:
    """Workspace file paths already approved via WriteFile Auto Review cards in this turn."""
    rows = database.execute(
        f"SELECT b.arguments FROM auto_review_blocks b WHERE b.task_id = ? AND b.tool IN {_NAMED}"
        f" AND {_ALLOWED_THIS_TURN}",
        (task_id, _names("WriteFile")),
    ).fetchall()
    paths: list[str] = []
    for (raw_args,) in rows:
        try:
            loaded: object = json.loads(raw_args)
        except ValueError:
            continue
        if not isinstance(loaded, dict):
            continue
        path: object = cast(JsonObject, loaded).get("path")
        if isinstance(path, str) and path.strip() and path not in paths:
            paths.append(path)
    return paths


def alike_waiting(database: sqlite3.Connection, card_id: str) -> list[str]:
    """Oldest first; none for a card that is no Auto Review card."""
    rows = database.execute(
        "SELECT o.card_id FROM auto_review_blocks b JOIN auto_review_blocks o"
        " ON o.task_id = b.task_id AND o.tool = b.tool AND o.account IS b.account"
        " AND o.effect = b.effect AND o.site IS b.site AND o.card_id IS NOT NULL"
        " AND o.card_id != b.card_id AND o.decision IS NULL JOIN approvals a ON a.id = o.card_id"
        " AND a.kind = 'auto_review.action' AND a.status = 'pending'"
        " WHERE b.card_id = ? AND b.effect IS NOT NULL AND EXISTS (SELECT 1 FROM approvals ba"
        " WHERE ba.id = b.card_id AND ba.kind = 'auto_review.action')"
        " ORDER BY o.created_at, o.rowid",
        (card_id,),
    ).fetchall()
    return [str(row[0]) for row in rows]


def alike_key(database: sqlite3.Connection, card_id: str) -> tuple[str, str, str, str] | None:
    """None for a card with no block, a block with no effect, a call the floor held, and a screen
    input whose site couldn't be known."""
    row = database.execute(
        "SELECT tool, COALESCE(account, ''), effect, COALESCE(site, ''),"
        " json_extract(verdict, '$.decision') FROM auto_review_blocks"
        " WHERE card_id = ? AND effect IS NOT NULL LIMIT 1",
        (card_id,),
    ).fetchone()
    if row is None or row[4] == FLOOR_HELD:
        return None
    tool, account, effect, site, _decision = row
    return str(tool), str(account), str(effect), str(site)


def denied(database: sqlite3.Connection, session_id: str, tool: str, arguments: JsonObject) -> bool:
    """Whether the user denied exactly this call in this chat and has said nothing there since."""
    row = database.execute(
        f"SELECT 1 FROM auto_review_blocks b WHERE b.session_id = ? AND b.tool IN {_NAMED}"
        " AND b.arguments = ? AND b.decision = 'denied' AND NOT EXISTS ("
        " SELECT 1 FROM messages m WHERE m.session_id = b.session_id AND m.role = 'user'"
        " AND m.id > b.heard_through"
        " AND COALESCE(json_extract(m.display_metadata, '$.from_atlas'), 0) = 0) LIMIT 1",
        (session_id, _names(tool), canonical(arguments)),
    ).fetchone()
    return row is not None


_NAMED = "(SELECT value FROM json_each(?))"


def _names(tool: str) -> str:
    return json.dumps([tool, *old_names(tool)])


def _find(database: sqlite3.Connection, where: str, values: tuple[object, ...]) -> Block | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM auto_review_blocks WHERE {where} LIMIT 1", values
    ).fetchone()
    return None if row is None else _block(row)


def _block(row: tuple[Any, ...]) -> Block:
    (
        block_id,
        session_id,
        task_id,
        tool,
        arguments,
        reason,
        rule,
        verdict,
        failed,
        review_id,
        run_id,
        card_id,
        decision,
        site,
    ) = row
    return Block(
        block_id,
        session_id,
        task_id,
        tool,
        arguments,
        reason,
        rule,
        cast(JsonObject, json.loads(verdict)),
        bool(failed),
        review_id,
        run_id,
        card_id,
        cast(Decision | None, decision),
        site,
    )
