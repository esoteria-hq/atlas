"""The free pre-check of a schedule that watches pages, feeds or mailboxes
(`ScheduleTrigger.watches`): each watched source is read as its kind reads it
(`routine_watches.WATCH_KINDS`) and compared with the last handled snapshot before any model
call. Nothing changed: the run finishes quiet with no model call."""

import difflib
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

from atlas import config
from atlas.api import research_observation_context
from atlas.api.routine_watches import Reading, Watch, kind_of
from atlas.authority import guarded
from atlas.harness.agent import Clock
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.integrations.tavily import Tavily, WebError
from atlas.store import (
    allowances,
    execution_cards,
    routine_memory,
    routine_recovery,
    sessions,
    tasks,
)
from atlas.store.db import transaction

_SCRIPT_TIMEOUT_SECONDS = 30
_SCRIPT_OUTPUT_CHARS = 12_000
_SCRIPT_ERROR_CHARS = 400


def _watches(card: execution_cards.Card | None) -> list[Watch]:
    if card is None:
        return []
    trigger: dict[str, object] = json.loads(card.definition_json).get("trigger") or {}
    watches = trigger.get("watches")
    if not isinstance(watches, list):
        return []
    return [cast(Watch, each) for each in cast(list[object], watches) if isinstance(each, dict)]


def _check_script(card: execution_cards.Card | None) -> str | None:
    if card is None:
        return None
    trigger: dict[str, object] = json.loads(card.definition_json).get("trigger") or {}
    script = trigger.get("check_script")
    return script if isinstance(script, str) and script.strip() else None


def has_source(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """Only an occurrence without a saved observation needs its initial source comparison."""
    observed = database.execute(
        "SELECT 1 FROM routine_progress WHERE task_id=? AND observation IS NOT NULL", (task.id,)
    ).fetchone()
    card = execution_cards.find(database, task.id)
    return bool((_watches(card) or _check_script(card)) and task.iterations == 0 and not observed)


@dataclass(frozen=True)
class _Prepared:
    card: execution_cards.Card
    watches: list[Watch]
    snapshot: str | None
    script_output: str | None


async def prepare(
    database: sqlite3.Connection,
    task: tasks.Task,
    web: Tavily | None,
    clock: Clock,
    providers: Providers | None = None,
    computer: CloudComputer | None = None,
) -> bool:
    """Start the model only for a pending change or non-empty pre-check script output."""
    card = execution_cards.find(database, task.id)
    assert card is not None
    watches = _watches(card)
    script = _check_script(card)
    reading = Reading(database, task, clock, web, providers, computer)
    token = allowances.execution_allowance.set(
        allowances.ExecutionAllowance(database, task.id, clock)
    )
    try:
        prepared = await _collect_sources(reading, card, watches, script)
        if prepared is None:
            return False
    except allowances.AllowanceExceeded as error:
        tasks.finish(
            database,
            task,
            "waiting",
            now=clock().timestamp(),
            wait_reason="budget",
            result=str(error),
        )
        return False
    except (WebError, ProviderError, CloudComputerError, ValueError, TimeoutError) as error:
        return _handle_prepare_error(
            database, task, clock, error, script_only=bool(script and not watches)
        )
    finally:
        allowances.execution_allowance.reset(token)
    if not tasks.owned(database, task, now=clock().timestamp()):
        return False
    return _finish_prepare(reading, prepared)


async def _collect_sources(
    reading: Reading,
    card: execution_cards.Card,
    watches: list[Watch],
    script: str | None,
) -> _Prepared | None:
    def check() -> None:
        if not tasks.owned(reading.database, reading.task, now=reading.clock().timestamp()):
            raise ValueError("This monitor stopped or lost ownership.")
        for watch in watches:
            if stopped := kind_of(watch).stopped():
                raise ValueError(stopped)

    script_output: str | None = None
    snapshot: str | None = None
    with guarded(check):
        if script is not None:
            script_output, failed_reason = await _run_check_script(
                reading.task, reading.computer, script, check
            )
            if failed_reason is not None:
                if tasks.owned(reading.database, reading.task, now=reading.clock().timestamp()):
                    tasks.finish(
                        reading.database,
                        reading.task,
                        "failed",
                        now=reading.clock().timestamp(),
                        result=failed_reason,
                    )
                return None
        if watches:
            snapshot = await _read_snapshots(reading, watches)
    return _Prepared(card=card, watches=watches, snapshot=snapshot, script_output=script_output)


async def _read_snapshots(reading: Reading, watches: list[Watch]) -> str:
    snapshots = [await kind_of(watch).snapshot(reading, watch) for watch in watches]
    if len(snapshots) == 1:
        return snapshots[0]
    return json.dumps(
        {_watched(reading.database, w): each for w, each in zip(watches, snapshots, strict=True)},
        sort_keys=True,
    )


async def _run_check_script(
    task: tasks.Task,
    computer: CloudComputer | None,
    script: str,
    check: Callable[[], None],
) -> tuple[str | None, str | None]:
    whole = whole_cloud_computer(computer)
    if whole is None:
        return None, "Pre-check script requires a cloud computer."
    asker = Asker(task.session_id, task.trigger, task.id, task.epoch, check)
    result = await whole.run(
        script,
        time_limit=_SCRIPT_TIMEOUT_SECONDS,
        asker=asker,
        command_id=f"check-script-{task.id}",
    )
    if result.timed_out:
        return None, f"Pre-check script timed out after {_SCRIPT_TIMEOUT_SECONDS} seconds."
    if result.stopped:
        return None, "Pre-check script was stopped."
    if result.exit_code != 0:
        snippet = " ".join(result.output.strip().split())[:_SCRIPT_ERROR_CHARS]
        code = "unknown" if result.exit_code is None else str(result.exit_code)
        detail = (
            f"Pre-check script failed (exit {code}): {snippet}"
            if snippet
            else f"Pre-check script failed (exit {code})."
        )
        return None, detail
    return result.output.strip(), None


def _handle_prepare_error(
    database: sqlite3.Connection,
    task: tasks.Task,
    clock: Clock,
    error: Exception,
    *,
    script_only: bool,
) -> bool:
    if not tasks.owned(database, task, now=clock().timestamp()):
        return False
    transient = (
        isinstance(error, TimeoutError)
        or isinstance(error, WebError)
        and error.retryable
        or isinstance(error, ProviderError)
        and error.kind == "rate_limited"
    )
    if (
        not script_only
        and transient
        and routine_recovery.defer(database, task, str(error), clock().timestamp())
    ):
        tasks.finish(
            database,
            task,
            "waiting",
            now=clock().timestamp(),
            wait_reason="routine-retry",
            result=str(error),
        )
        return False
    prefix = (
        "Pre-check script failed: " if script_only else "Monitoring source could not be checked: "
    )
    tasks.finish(database, task, "failed", now=clock().timestamp(), result=prefix + str(error))
    return False


def _finish_prepare(reading: Reading, prepared: _Prepared) -> bool:
    database, task, clock = reading.database, reading.task, reading.clock
    if prepared.watches and prepared.snapshot is not None:
        return compare(
            database,
            task,
            clock,
            prepared.card,
            prepared.watches,
            prepared.snapshot,
            script_output=prepared.script_output,
        )
    if not prepared.script_output:
        with transaction(database):
            routine_memory.stage(database, task.id, {})
            database.execute(
                "UPDATE routine_progress SET observation=?,quiet=1 WHERE task_id=?",
                ("", task.id),
            )
            tasks.finish(
                database,
                task,
                "completed",
                now=clock().timestamp(),
                result="Pre-check script produced no output; skipped.",
            )
        return False
    with transaction(database):
        routine_memory.stage(database, task.id, {})
        database.execute(
            "UPDATE routine_progress SET observation=? WHERE task_id=?",
            (prepared.script_output[:_SCRIPT_OUTPUT_CHARS], task.id),
        )
        _record_script_message(database, task, clock, prepared.script_output)
    return True


def _record_script_message(
    database: sqlite3.Connection,
    task: tasks.Task,
    clock: Clock,
    script_output: str,
) -> None:
    now = clock().timestamp()
    body = (
        f"<script_output>\n{script_output[:_SCRIPT_OUTPUT_CHARS]}\n</script_output>\n"
        "The pre-check script found output for this scheduled run. "
        "Continue with the routine instructions using this output."
    )
    sessions.add_message(
        database,
        task.session_id,
        sessions.Message(
            "user",
            body,
            display_metadata=sessions.DisplayMetadata(from_atlas=True),
        ),
        now=now,
    )


def compare(
    database: sqlite3.Connection,
    task: tasks.Task,
    clock: Clock,
    card: execution_cards.Card,
    watches: list[Watch],
    snapshot: str,
    *,
    script_output: str | None = None,
) -> bool:
    row = database.execute(
        "SELECT scope,handled_snapshot,last_success_at FROM routine_memory WHERE routine_id=?",
        (card.routine_id,),
    ).fetchone()
    if row is None or row[0] != card.memory_scope:
        tasks.finish(
            database,
            task,
            "failed",
            now=clock().timestamp(),
            result="Routine sources changed during the check. Run the current definition.",
        )
        return False
    previous = row[1]
    with transaction(database):
        database.execute(
            "UPDATE routine_memory SET observed_snapshot=? WHERE routine_id=?",
            (snapshot, card.routine_id),
        )
        routine_memory.stage(database, task.id, {})
        database.execute(
            "UPDATE routine_progress SET observation=? WHERE task_id=?", (snapshot, task.id)
        )
        if previous is None or previous == snapshot:
            if not script_output:
                database.execute("UPDATE routine_progress SET quiet=1 WHERE task_id=?", (task.id,))
                tasks.finish(
                    database,
                    task,
                    "completed",
                    now=clock().timestamp(),
                    result="Baseline recorded; watching for changes."
                    if previous is None
                    else "Checked; source unchanged.",
                )
                return False
        else:
            now = clock().timestamp()
            sessions.add_message(
                database,
                task.session_id,
                sessions.Message(
                    "user",
                    research_observation_context.message(
                        " and ".join(_watched(database, watch) for watch in watches),
                        snapshot,
                        previous,
                        difference(previous, snapshot),
                        last_at=row[2],
                        now=now,
                        zone=config.rep_timezone(),
                    ),
                    display_metadata=sessions.DisplayMetadata(from_atlas=True),
                ),
                now=now,
            )
        if script_output:
            _record_script_message(database, task, clock, script_output)
    return True


def _watched(database: sqlite3.Connection, watch: Watch) -> str:
    return kind_of(watch).named(database, watch)


def difference(previous: str, current: str) -> str:
    return "\n".join(
        difflib.unified_diff(
            previous.split(), current.split(), fromfile="handled", tofile="observed"
        )
    )[:12000]
