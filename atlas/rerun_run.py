"""Rerun a whole run (GLOSSARY: Rerun): today's harness runs it again from the start its Trace
recorded, on a throwaway copy of the profile, with every tool call answered from the Trace, so an
Admin sees what a fix would have done.

Each tool call is matched to the first recorded call of the same tool with the same arguments not
yet used; one with no match ends the Rerun there, saying what it wanted. No tool runs, so nothing
reaches the rep's apps, and the copy is deleted after: the rep's chats, memory, cards and spending
are never touched. The model calls are live, on the key given.
"""

import os
import shutil
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI

from atlas import config
from atlas.harness import rerun_state, task_authority
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete, ToolComplete, ToolStart
from atlas.harness.prompt import Trigger
from atlas.store import db, finished_work, runs, tasks, trace_texts, traces
from atlas.store.lifecycles import TASKS
from atlas.tools.registry import ToolOutcome, parse_arguments

_NOT_RECORDED = '{"error": "This call is not in the Trace being rerun, so it was not run."}'


class NotRerunnable(Exception):
    """The run can't be rerun whole: why, in an Admin's words."""


@dataclass(frozen=True)
class Step:
    """A tool call the Rerun asked for: whether the Trace had it (and so answered it)."""

    name: str
    arguments: Any
    recorded: bool


@dataclass
class WholeRerun:
    """What the run did again: its tool calls in order, the first the Trace never recorded (when
    one ended it), and its answer beside the one recorded."""

    recorded_answer: str
    answer: str = ""
    ending: str = ""
    # What its model calls cost, paid by whoever ran it: never the rep's spending.
    cost_usd: float = 0.0
    steps: list[Step] = field(default_factory=list[Step])
    diverged: Step | None = None


async def whole(
    source: sqlite3.Connection, run_id: str, client: AsyncOpenAI, *, home: Path
) -> WholeRerun:
    """Rerun `run_id`, read from `source`, in a new profile at `home`, deleted after. While it
    runs, ATLAS_HOME is `home`, so every path the harness reads is the copy's. Raises
    NotRerunnable."""
    run = runs.find(source, run_id)
    start = runs.start_of(source, run_id) if run else None
    if start is None and finished_work.start_went(source, run_id):
        raise NotRerunnable(
            f"Run {run_id} is Atlas's own work, whose start was kept"
            f" {finished_work.START_KEEP_DAYS} days after"
            " it ended (as long as its work when it failed or was flagged); rerun one of its"
            " calls instead (--call)."
        )
    if run is None or start is None or start.message_id is None:
        raise NotRerunnable(f"Run {run_id} has no recorded start to rerun it from.")
    if not start.state:
        raise NotRerunnable(f"Run {run_id} has no complete recorded starting state.")
    authority = rerun_state.authority(start.state)
    if authority is None or not isinstance(start.state.get("task"), dict):
        raise NotRerunnable(f"Run {run_id} has no complete recorded authority and task state.")
    asked = next(
        (message for message in start.state["messages"] if message["id"] == start.message_id),
        None,
    )
    if asked is None:
        raise NotRerunnable(f"Run {run_id}'s message is no longer stored.")
    recorded = traces.tool_calls(source, run_id)
    own = [call for call in traces.calls(source, run_id) if call.kind == "run"]
    result = WholeRerun(own[-1].output.text if own else "")
    _copy(source, home, start.memory, run.session_id, start.state)
    before = os.environ.get("ATLAS_HOME")
    os.environ["ATLAS_HOME"] = str(home)
    try:
        await _again(
            run,
            start.message_id,
            str(asked["content"]),
            client,
            _answers(recorded, result),
            result,
            start.state,
            authority,
        )
    finally:
        if before is None:
            os.environ.pop("ATLAS_HOME", None)
        else:
            os.environ["ATLAS_HOME"] = before
        shutil.rmtree(home, ignore_errors=True)
    return result


async def _again(
    run: runs.Run,
    message_id: int,
    text: str,
    client: AsyncOpenAI,
    answers: Callable[[str, str], ToolOutcome],
    result: WholeRerun,
    state: dict[str, Any],
    authority: task_authority.Authority,
) -> None:
    database = db.connect()
    started = datetime.fromtimestamp(run.started_at, UTC)
    # The copy holds the rep's calls too: the Rerun's are the ones from here on.
    (begun,) = database.execute("SELECT coalesce(max(rowid), 0) FROM trace_calls").fetchone()
    agent = Agent(
        database,
        client,
        language_model=config.language_model(),
        profile="rerun",
        clock=lambda: started,
        tool_answers=answers,
    )
    try:
        saved = state["task"]
        task = tasks.begin(
            database,
            session_id=run.session_id,
            message_id=message_id,
            instruction=saved["instruction"],
            trigger=run.trigger,
            toolset=run.toolset,
            parent_id=saved["parent_id"],
            # Its type and readonly, so it is rebuilt as the kind of run it was (`kind_of`): an
            # Open item's check, not Atlas's own work.
            subagent_type=saved.get("subagent_type"),
            readonly=bool(saved.get("readonly")),
            owner=agent.owner,
            now=run.started_at,
        )
        rerun_state.directions(database, task.id, authority)
        rerun_state.history(database, task, state)
        with task_authority.replaying(database, task.id, authority, answers=answers):
            again = agent.run(
                run.session_id,
                text,
                trigger=_trigger(run.trigger),
                toolset=run.toolset,
                resume_task=task,
            )
            async for event in again.events:
                match event:
                    case ToolStart(name=name, arguments=arguments):
                        result.steps.append(Step(name, arguments, recorded=True))
                    case ToolComplete() if (
                        result.diverged is not None and result.steps[-1].recorded
                    ):
                        result.steps[-1] = result.diverged
                        again.control.stop()
                    case MessageComplete(status=status, text=answer):
                        result.ending, result.answer = status, answer
                    case _:
                        pass
    finally:
        await agent.aclose()
        (result.cost_usd,) = database.execute(
            "SELECT coalesce(sum(cost_usd), 0) FROM trace_calls WHERE rowid > ?", (begun,)
        ).fetchone()
        database.close()


def _answers(
    recorded: list[traces.TracedTool], result: WholeRerun
) -> Callable[[str, str], ToolOutcome]:
    unused = list(recorded)

    def answer(name: str, arguments: str) -> ToolOutcome:
        parsed = parse_arguments(arguments)
        wanted = parsed if parsed is not None else arguments
        # The Trace keeps arguments scrubbed of secrets (`traces.tool_called`): compare alike.
        kept = trace_texts.scrubbed(arguments)
        recorded_as = parse_arguments(kept)
        stored = recorded_as if recorded_as is not None else kept
        for each in unused:
            if each.name == name and each.arguments == stored:
                unused.remove(each)
                return ToolOutcome(
                    each.output,
                    each.ok,
                    each.summary,
                    ends_run=each.ends_run,
                    recorded_output=each.output,
                )
        result.diverged = Step(name, wanted, recorded=False)
        return ToolOutcome(_NOT_RECORDED, False, "Not in the Trace", ends_run=True)

    return answer


def _copy(
    source: sqlite3.Connection,
    home: Path,
    memory: dict[str, str],
    session_id: str,
    state: dict[str, Any],
) -> None:
    """The profile's database and its memory as the run began, at `home`; no task is left going
    in it, so the Rerun is never queued behind one."""
    home.mkdir(parents=True)
    copy = sqlite3.connect(home / "atlas.db")
    try:
        source.backup(copy)
        # A later Stop in the real family must not cancel its isolated historical replay.
        copy.execute("UPDATE tasks SET stop_requested = 0")
        copy.execute(
            "UPDATE tasks SET status = 'stopped', owner = NULL, lease_until = 0"
            f" WHERE status IN {TASKS.sql('going')}"
        )
        copy.commit()
        rerun_state.restore(copy, home, session_id, state)
    finally:
        copy.close()
    (home / "memories").mkdir()
    for name, words in memory.items():
        (home / "memories" / name).write_text(words)


def _trigger(trigger: str) -> Trigger:
    match trigger:
        case "chat" | "compose" | "job" | "event":
            return trigger
        case _:
            raise NotRerunnable(f"A run started by {trigger} can't be rerun.")
