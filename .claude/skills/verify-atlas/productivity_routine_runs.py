"""A routine's runs for the scenarios of `productivity-engine.py` (features/routines.md, One run
at a time, and Pause and Resume pressed close together): the user stops a run that waits on its
draft, runs the routine again, and presses Continue on the stopped run while the newer one works;
or pauses the routine while its run waits its turn. `SCENARIOS` joins the engine fixture's
scenarios by name; each takes its `Fixture`."""

import sqlite3
from typing import Any

import card_tour  # beside this file, on the path as the script's own folder

from atlas.api import task_recovery
from atlas.harness.agent import Agent
from atlas.store import tasks
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

# The routine the recipe saves (`rpc routine.save`) for `hold-routine-runs`.
ONE_AT_A_TIME = {
    "name": "Weekly market note",
    "instruction": "Write the weekly market note for the sales team in one line",
}

# The holds `hold-routine-runs` queued, in the order the routine's runs reach them.
_held: list[Hold] = []


def _hold_routine_runs(fixture: Any) -> dict[str, object]:
    """The routine's runs, in the order they ask the model: the first drafts the note to the
    team and puts its card up (it then waits on the draft's Send); the next two each hold before
    their last words until `release-routine-runs`. Every model call of these runs is routed by
    the routine's instruction, so the replies go in the order the runs ask."""
    model: FakeOpenAI = fixture.model
    its_run = card_tour.holding(ONE_AT_A_TIME["instruction"])
    draft = {
        "platform": "email",
        "account": fixture.address,
        "to": ["team@example.test"],
        "subject": "Market note",
        "body": "Buyers are asking about carbon reporting.",
    }
    card = {
        "title": "This week's market note is drafted",
        "text": "Buyers are asking about carbon reporting. The note waits for your Send.",
        "category": "answer",
        "reason": "The sales team reads it each week.",
        "intent": "prepared_action",
    }
    model.reply(
        ToolCall("DraftExternalMessage", draft), ToolCall("PublishResultCard", card), when=its_run
    )
    for n in ("two", "three"):
        hold = Hold()
        _held.append(hold)
        model.reply(hold, f"Market note {n} is written.", when=its_run)
    return {"holding": "the routine's runs after the first", "routine": ONE_AT_A_TIME}


def _release_routine_runs(_fixture: Any) -> dict[str, object]:
    """Let every held run that has reached its hold go on; one not yet there stays held."""
    reached = [n for n, hold in enumerate(_held, 1) if hold.reached()]
    for n in reached:
        _held[n - 1].release()
    return {
        "released": reached,
        "still_held": [n for n in range(1, len(_held) + 1) if n not in reached],
    }


# Whether the pass takes up no run of the routine (`hold-take-up`), and the pass's own check.
_taking_up = {"held": False}
_held_before = task_recovery._held  # pyright: ignore[reportPrivateUsage] - wrapped, not changed


def _held_or_busy(agent: Agent, database: sqlite3.Connection, task: tasks.Task, now: float) -> bool:
    if _taking_up["held"] and ONE_AT_A_TIME["instruction"] in task.instruction:
        return True
    return _held_before(agent, database, task, now)


def _hold_take_up(_fixture: Any) -> dict[str, object]:
    """The pass takes up no run of the routine until `release-take-up`, as when Atlas is busy
    with other work (its active tasks full): a run admitted now waits its turn, queued."""
    task_recovery._held = _held_or_busy  # pyright: ignore[reportPrivateUsage] - the pass's check
    _taking_up["held"] = True
    return {"holding": "the routine's runs, queued", "routine": ONE_AT_A_TIME}


def _release_take_up(_fixture: Any) -> dict[str, object]:
    _taking_up["held"] = False
    return {"released": "the routine's queued runs"}


SCENARIOS = {
    "hold-routine-runs": _hold_routine_runs,
    "release-routine-runs": _release_routine_runs,
    "hold-take-up": _hold_take_up,
    "release-take-up": _release_take_up,
}
