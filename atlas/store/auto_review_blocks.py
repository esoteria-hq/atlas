"""Each action Auto Review blocked, or couldn't review, kept beside the Trace's record of that
review (GLOSSARY: Auto Review): the call, the reviewer's reason and suggested rule, the Auto Review
card Atlas's retry made for it, and what the user did with that card (allowed once, always
allowed, denied). A retry asking for approval finds its block here; an allowed Auto Review card
lasts the turn (Grok's "Allow lasts for this turn"), letting the task's later calls of the same
tool, account and effect go unreviewed until the user's next message; and a denied action stays
refused until the user's next message in its chat. A call the floor holds on its Auto Review card
is kept here too, with no review (`held_by_floor`), so its card's Allow works as any other's."""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, Literal, cast

from atlas.store.db import transaction
from atlas.tool_names import old_names

type JsonObject = dict[str, Any]
type Decision = Literal["allowed_once", "always_allowed", "denied"]

# The calls that run only inside Atlas's run, which no card can carry out: Allow on their Auto
# Review card carries the run on instead, and the run's same call then passes review once
# (`use_allowance`), Grok's way, where what runs on Approve is the bot's next turn. A block or card
# kept before its tool was renamed names it by an old name (`atlas.tool_names`).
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

# On an Auto Review card's payload: a call the run that made it makes again once the user allows
# it, whatever its tool (a Subagent's: its Allow wakes that Subagent). Every call of a tool
# `RETRIED_IN_ITS_RUN` is one too.
IN_RUN = "in_run"
# Whether block `b`'s call is retried in its run, as SQL.
_RETRIED_IN_RUN = (
    f"(b.tool IN ({', '.join(repr(tool) for tool in sorted(RETRIED_IN_ITS_RUN))}) OR EXISTS ("
    " SELECT 1 FROM approvals ra WHERE ra.id = b.card_id"
    f" AND json_extract(ra.payload, '$.{IN_RUN}') = 1))"
)

# The verdict's decision on a block the floor held, beside the reviewer's ALLOW and BLOCK and
# REVIEW_FAILED.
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
    # The call's own arguments as canonical JSON (`canonical`).
    arguments: str
    reason: str
    proposed_allow_rule: str | None
    verdict: JsonObject
    review_failed: bool
    review_id: str
    run_id: str | None
    card_id: str | None
    decision: Decision | None
    # The site a cloud computer input acted on (`auto_review_calls.site_of`); None otherwise or
    # when it couldn't be known.
    site: str | None = None


def canonical(arguments: JsonObject) -> str:
    """The one spelling of a call's arguments two calls share when they are the same call."""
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
    """A call the floor keeps on its Auto Review card whatever the reviewer would say
    (`floor.app_input_clear`), which no reviewer saw: kept with no review's record (`review_id`
    empty) and its verdict `FLOOR_HELD`, so it counts as no review of Auto Review's."""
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
    """The task's latest block of exactly this call that no card was made for yet: the one a
    retry asking for approval brings to the user. None when the call changed since."""
    return _find(
        database,
        f"task_id = ? AND tool IN {_NAMED} AND arguments = ? AND card_id IS NULL"
        " ORDER BY created_at DESC, rowid DESC",
        (task_id, _names(tool), canonical(arguments)),
    )


def blocked_before(
    database: sqlite3.Connection, block: Block, tool: str, arguments: JsonObject
) -> bool:
    """Whether exactly this call was blocked earlier in `block`'s chat, before `block`."""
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


def decided(database: sqlite3.Connection, card_id: str, decision: Decision, *, now: float) -> None:
    """What the user did with the card. A denial holds through the card's chat as it stands now:
    until the user's next message there."""
    with transaction(database):
        database.execute(
            "UPDATE auto_review_blocks SET decision = ?, decided_at = ?, heard_through = ("
            " SELECT COALESCE(MAX(m.id), 0) FROM messages m"
            " WHERE m.session_id = auto_review_blocks.session_id)"
            " WHERE card_id = ? AND decision IS NULL",
            (decision, now, card_id),
        )


def retried_in_run_sql() -> str:
    """Whether block `b`'s call is one its run makes again once allowed, as SQL over `b`."""
    return _RETRIED_IN_RUN


def use_allowance(
    database: sqlite3.Connection, task_id: str, tool: str, arguments: JsonObject, *, now: float
) -> bool:
    """Whether the user allowed exactly this call, one its run makes again (a tool
    `RETRIED_IN_ITS_RUN`, or a Subagent's, `IN_RUN`), on its Auto Review card in this task, an
    allowance not used yet; True uses it, so it covers one call."""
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


# A turn's allowance: an Auto Review card of the task the user allowed, and no message of theirs
# in its chat since. `b` is the allowed block.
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
    """Whether the user allowed a call of `tool` in `account` with `effect` on `site` (a cloud
    computer input's, `auto_review_calls.site_of`; None for any other call) on its Auto Review
    card in this task (its root's, for a Subagent's call) and has said nothing in its chat
    since:
    Allow once lasts the turn, ended for a background run by that run's end, since its task's
    work is then done. Only an Auto Review card's Allow counts; a draft card the user sent
    allows that message alone."""
    row = database.execute(
        f"SELECT 1 FROM auto_review_blocks b WHERE b.task_id = ? AND b.tool IN {_NAMED}"
        f" AND b.account IS ? AND b.effect = ? AND b.site IS ? AND {_ALLOWED_THIS_TURN} LIMIT 1",
        (task_id, _names(tool), account, effect, site),
    ).fetchone()
    return row is not None


def alike_waiting(database: sqlite3.Connection, card_id: str) -> list[str]:
    """The other Auto Review cards still waiting in the same task as `card_id`'s block, for calls
    of the same tool, account, effect and site: the ones the user's Allow on it lets go too, since
    Allow once lasts the turn. Oldest first; none for a card that is no Auto Review card (a draft
    card the user sent allows that message alone)."""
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
    """What two Auto Review cards share when one's Allow lets the other go (`alike_waiting`):
    the tool, account, effect and site of `card_id`'s block. None for a card with no block, a
    block with no effect, a call the floor held on its card (`FLOOR_HELD`), and a screen input
    whose site couldn't be known, none of which lets another card go."""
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


# A block's tool among `_names`: one kept before its tool was renamed names it as it was.
_NAMED = "(SELECT value FROM json_each(?))"


def _names(tool: str) -> str:
    """`tool` and the names it had before (`atlas.tool_names`), as `_NAMED` reads them."""
    return json.dumps([tool, *old_names(tool)])


def _find(database: sqlite3.Connection, where: str, values: tuple[object, ...]) -> Block | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM auto_review_blocks WHERE {where} LIMIT 1", values
    ).fetchone()
    if row is None:
        return None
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
