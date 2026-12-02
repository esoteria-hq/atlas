"""The authority a task carries, which the Task note (`task_context`) reads: how its work
started (`origin`), the user's own directions, the routine they accepted, Atlas's standing purpose
for work it starts itself, the paid quote they accepted (from the server's records only), the
limits carried down from the original task or routine, and the change that started the run
(evidence, never a request). A later check finishing a task the user asked for carries that
task's authority, no more and no less."""

import json
import sqlite3
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Any

from atlas.harness import earlier_requests
from atlas.harness.prompt_sentences import ITS_CHANGES_FOLLOW_THE_USERS_SETTINGS
from atlas.store import (
    accepted_quotes,
    execution_cards,
    next_check_authority,
    open_items,
    routine_automation,
    routines,
    task_directions,
    tasks,
)
from atlas.store.execution_cards import Origin, WorkOrigin
from atlas.tools.registry import ToolOutcome

type JsonObject = dict[str, Any]

# What work Atlas starts on its own may do, matching the main instructions' "What you can do on
# your own".
STANDING_PURPOSE = (
    "Work Atlas starts on its own (a wake-up, a check of its own) may investigate, prepare, "
    "keep Atlas's own tracking up to date (Open items, progress, and saving to memory what it "
    "heard, which waits for the user to keep it) and keep "
    "the user's "
    "CRM records current from relevant, current evidence. It prepares the reply, message, "
    "comment, invitation answer or other change the user would most likely want as that "
    "action's card, which does nothing until the user's yes. "
    f"{ITS_CHANGES_FOLLOW_THE_USERS_SETTINGS}"
)

# The parts of an admitted routine's definition that say what it is for.
_MANDATE = ("name", "instruction")


@dataclass(frozen=True)
class Authority:
    """A task's authority. `request_context` is what the user's request was sent with (what was
    on screen or in the chat), only for work the user asked for or a check continuing it."""

    origin: Origin
    user_directions: list[task_directions.Direction]
    routine_mandate: JsonObject | None = None
    standing_purpose: str | None = None
    accepted_quote: JsonObject | None = None
    inherited_scope: JsonObject | None = None
    trigger: str | None = None
    request_context: str | None = None
    earlier_user_requests: JsonObject | None = None


@dataclass
class _Replay:
    database: sqlite3.Connection
    task_id: str
    authority: Authority
    answers: Callable[[str, str], ToolOutcome]
    active: bool = True


_replay: ContextVar[_Replay | None] = ContextVar("replay_authority", default=None)


@contextmanager
def replaying(
    database: sqlite3.Connection,
    task_id: str,
    authority: Authority,
    *,
    answers: Callable[[str, str], ToolOutcome],
) -> Generator[None]:
    """Restore recorded trust for exactly one throwaway replay task. The caller must pass the
    same recorded-answer callback to its Agent; the harness enforces its identity before turns."""
    if not callable(answers):
        raise ValueError("Replay authority requires recorded tool answers")
    replay = _Replay(database, task_id, authority, answers)
    token = _replay.set(replay)
    try:
        yield
    finally:
        replay.active = False
        _replay.reset(token)


def assert_replay_answers(
    database: sqlite3.Connection,
    task_id: str,
    answers: Callable[[str, str], ToolOutcome] | None,
) -> None:
    """A scoped replay task must use exactly the recorded-answer callback that admitted it."""
    replay = _replay.get()
    if (
        replay is not None
        and replay.active
        and replay.database is database
        and replay.task_id == task_id
        and answers is not replay.answers
    ):
        raise ValueError("Replay authority requires the same recorded tool answers")


def of(database: sqlite3.Connection, task: tasks.Task) -> Authority:
    """The authority of `task`'s work, read from its root (a Subagent works within its parent's).
    A check continuing another task whose task is gone (its chat deleted) keeps the request its
    routine recorded when it was scheduled."""
    replay = _replay.get()
    if (
        replay is not None
        and replay.active
        and replay.database is database
        and replay.task_id == task.id
    ):
        return replay.authority
    root = tasks.root(database, task)
    if root.toolset == "financial":
        return _financial(database, root)
    started = execution_cards.origin(database, root.id)
    if started.origin != "task_continuation":
        return _own(database, root, started)
    original = tasks.find(database, started.continues_task_id or "")
    base = (
        _own(database, tasks.root(database, original), _started(database, original))
        if original
        else _recorded(database, started)
    )
    if base.origin == "atlas_initiated":
        return _own(database, root, replace(started, origin="atlas_initiated"))
    own = _inherited(database, started)
    return Authority(
        origin="task_continuation",
        user_directions=base.user_directions
        + task_directions.user_directions(database, root, began_with_theirs=False),
        routine_mandate=base.routine_mandate,
        accepted_quote=base.accepted_quote,
        inherited_scope=_joined(base.inherited_scope, own),
        trigger=_started_by(database, root),
        request_context=base.request_context,
        earlier_user_requests=base.earlier_user_requests,
    )


def _started(database: sqlite3.Connection, task: tasks.Task) -> WorkOrigin:
    return execution_cards.origin(database, tasks.root(database, task).id)


def _own(database: sqlite3.Connection, root: tasks.Task, started: WorkOrigin) -> Authority:
    """The authority of work that is no continuation of another task's."""
    if started.origin == "user_request":
        return Authority(
            origin="user_request",
            user_directions=task_directions.user_directions(database, root, began_with_theirs=True),
            accepted_quote=accepted_quotes.accepted_quote(database, root),
            request_context=_first_words(database, root),
            earlier_user_requests=earlier_requests.context(database, root),
        )
    directions = task_directions.user_directions(database, root, began_with_theirs=False)
    inherited = _inherited(database, started)
    trigger = _first_words(database, root) if root.trigger == "event" else None
    if started.origin == "routine":
        return Authority(
            origin="routine",
            user_directions=directions,
            routine_mandate=_mandate(database, root, started.routine_id),
            accepted_quote=accepted_quotes.accepted_quote(database, root),
            inherited_scope=inherited,
            trigger=trigger,
        )
    if trigger is None:
        trigger = _started_by(database, root)
        followed = tasks.find(database, started.continues_task_id or "")
        change = (
            _first_words(database, followed) if followed and followed.trigger == "event" else None
        )
        if change:
            trigger = f"{trigger or ''}\n\nThe change it follows up: {change}".strip()
    return Authority(
        origin="atlas_initiated",
        user_directions=directions,
        standing_purpose=STANDING_PURPOSE,
        accepted_quote=accepted_quotes.accepted_quote(database, root),
        inherited_scope=inherited,
        trigger=trigger,
    )


def _recorded(database: sqlite3.Connection, started: WorkOrigin) -> Authority:
    """A continuation's original authority once its task is gone: the request its routine
    recorded when Atlas scheduled it, or its Open item kept when that work first wrote it."""
    if started.routine_id is None and started.open_item_id is not None:
        kept = next_check_authority.of(database, started.open_item_id)
        item = open_items.get(database, started.open_item_id)
        said = (
            [task_directions.Direction(kept.request, item.created_at, "spoken")]
            if kept and kept.request and item
            else []
        )
        return Authority(origin="user_request", user_directions=said)
    origins = routine_automation.origins(database, started.routine_id or "")
    return Authority(
        origin="user_request",
        user_directions=[
            task_directions.Direction(origins[0].request, origins[0].created_at, "spoken")
        ]
        if origins
        else [],
    )


def _mandate(
    database: sqlite3.Connection, root: tasks.Task, routine_id: str | None
) -> JsonObject | None:
    """The routine as the run was admitted with it, else as it stands."""
    card = execution_cards.find(database, root.id)
    definition: JsonObject = json.loads(card.definition_json) if card else {}
    if not definition and routine_id and (routine := routines.find(database, routine_id)):
        definition = routines.definition(database, routine)
    mandate = {key: definition[key] for key in _MANDATE if definition.get(key) not in _EMPTY}
    return mandate or None


_EMPTY: tuple[object, ...] = (None, "", {}, [])


def _inherited(database: sqlite3.Connection, started: WorkOrigin) -> JsonObject | None:
    """The limits an automatic routine, or an Open item's Next check, carries down from the work
    that scheduled it or wrote the item; None for a routine the user made, or none."""
    if started.routine_id is None and started.open_item_id is not None:
        kept = next_check_authority.of(database, started.open_item_id)
        limits: object = kept.limits if kept else None
    else:
        limits = routine_automation.scope(database, started.routine_id or "").get(
            "authority_limits"
        )
    return {"limits": limits} if limits not in _EMPTY else None


def _joined(original: JsonObject | None, own: JsonObject | None) -> JsonObject | None:
    if original and own:
        return {"original_task": original, "this_check": own}
    return original or own


def _started_by(database: sqlite3.Connection, root: tasks.Task) -> str | None:
    """What started a run no routine mandate describes: the change a wake-up began with, else
    the instruction a scheduled check began with (Atlas's own words, evidence of what it is for,
    never a request)."""
    if root.trigger == "event":
        return _first_words(database, root)
    return root.instruction or None


def _first_words(database: sqlite3.Connection, task: tasks.Task) -> str | None:
    """What the task's first message was sent as (the request with what was on screen, or the
    change that started a wake-up); for a routine's run, the change that started it alone, never
    the rest of its first message (what earlier runs recorded)."""
    start = routines.start_of(database, task.id)
    if start is not None:
        return start.what_changed
    row = database.execute(
        "SELECT api_content,content FROM messages WHERE id=? AND session_id=?",
        (task.message_id, task.session_id),
    ).fetchone()
    return (row[0] or row[1]) if row else None


def _financial(database: sqlite3.Connection, task: tasks.Task) -> Authority:
    from atlas.store.financial_evidence import origin_task

    row = database.execute(
        "SELECT kind,card_id FROM financial_cards WHERE session_id=?", (task.session_id,)
    ).fetchone()
    source = origin_task(database, row[0], row[1]) if row else None
    original = of(database, source) if source and source.id != task.id else None
    return Authority(
        origin="atlas_initiated",
        user_directions=original.user_directions if original else [],
        inherited_scope=original.inherited_scope if original else None,
        standing_purpose=(
            "Independently research an authored card's financial context "
            "using permitted connected "
            "and public reads. Classify the supported financial mechanism and estimate conditional "
            "money. Respect current user directions and account access. Research and checked "
            "internal financial bookkeeping only; do not execute the card or change external "
            "business records."
        ),
        trigger=task.instruction,
    )
