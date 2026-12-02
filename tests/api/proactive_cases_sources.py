"""The sources table's shared reads (tests/api/test_proactive_cases_sources_*.py): what a provider
hears for each delivery, the Wake-up inbox's rows from a source, the Wake-ups that ran, and what
the first was told. A row is data: what is delivered, then what callers see."""

import json
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from typing import Any

import pytest

from atlas.store import runs
from atlas.store.db import connect
from tests.api.model_calls import at_rest, deciding
from tests.api.proactive_cases import first_message, is_wake_up
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.runs_due import Settle
from tests.waits import until

type Json = dict[str, Any]


@dataclass(frozen=True)
class Heard:
    """What the provider hears for one delivery: its status and, when given, whether the engine
    called it a duplicate (`duplicate`) or how many (`duplicates`, Graph's batches)."""

    status: int
    duplicate: bool | None = None
    accepted: bool | None = None
    duplicates: int | None = None


@dataclass(frozen=True)
class Outcome:
    """What a row ends with: what each delivery heard, how many rows its source holds (and in
    which stages), how many Wake-ups ran, and words the first Wake-up's first message holds."""

    heard: tuple[Heard, ...]
    rows: int = 0
    stages: tuple[str, ...] | None = None
    wake_ups: int = 0
    told: tuple[str, ...] = ()


def rows(source: str) -> list[Json]:
    with closing(connect()) as database:
        return [
            {"stage": stage, "task_id": task_id, "why": why or "", "context": json.loads(context)}
            for stage, task_id, why, context in database.execute(
                "SELECT stage,task_id,closed_reason,context_json FROM proactive_observations "
                "WHERE source=? ORDER BY sequence",
                (source,),
            )
        ]


def wake_up_tasks() -> set[str]:
    with closing(connect()) as database:
        return {run.task_id or "" for run in runs.recent(database, toolset="wake_up", limit=200)}


def spare_replies(fake_openai: FakeOpenAI, count: int) -> None:
    for _ in range(count):
        fake_openai.reply("Looked into it quietly.", when=is_wake_up)


def heard(response: Any, expected: Heard) -> None:
    assert response.status_code == expected.status, (response.status_code, response.text)
    if expected.duplicate is not None or expected.accepted is not None:
        said = response.json()
        if expected.duplicate is not None:
            assert said["duplicate"] is expected.duplicate, said
        if expected.accepted is not None:
            assert said["accepted"] is expected.accepted, said
    if expected.duplicates is not None:
        assert response.json()["duplicates"] == expected.duplicates, response.json()


def read_and_admitted(fake_openai: FakeOpenAI) -> None:
    """Until whatever was delivered before now has been read and admitted, or never will be: a
    whole pass of each loop that carries an app's change to its Wake-up."""
    assert isinstance(fake_openai.settle, Settle)
    fake_openai.settle.read_and_admitted()


def settled(rpc: Rpc) -> bool:
    return at_rest(rpc.call("task.list")["tasks"]) and not deciding()


def check(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    source: str,
    outcome: Outcome,
    *,
    woken_before: set[str],
    requests_before: int,
    count_rows: Callable[[], list[Json]] | None = None,
) -> None:
    """Wait for the Wake-ups `outcome` expects (or, when it expects none, for what was delivered
    to have been read and admitted and the work it started to end), then check the source's rows
    and what the first Wake-up was told."""
    found = count_rows or (lambda: rows(source))
    if outcome.wake_ups:
        until(lambda: len(wake_up_tasks() - woken_before) >= outcome.wake_ups and settled(rpc))
    else:
        read_and_admitted(fake_openai)
        until(lambda: settled(rpc))
    kept = found()
    assert len(kept) == outcome.rows, kept
    if outcome.stages is not None:
        assert tuple(row["stage"] for row in kept) == outcome.stages, kept
    assert len(wake_up_tasks() - woken_before) == outcome.wake_ups
    if outcome.told:
        woken = [body for body in fake_openai.requests[requests_before:] if is_wake_up(body)]
        assert woken, "no Wake-up was told anything"
        opening = first_message(woken[0])
        for words in outcome.told:
            assert words in opening, (words, opening[:2000])


def rows_of(table: list[Any]) -> list[Any]:
    """Each row (id, sends, before, outcome[, why it fails today]) as a case."""
    return [
        pytest.param(
            *row[1:4],
            id=row[0],
            marks=[pytest.mark.xfail(strict=True, reason=row[4])] if len(row) > 4 else [],
        )
        for row in table
    ]


def nothing_on_its_way(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    """Until what the apps brought before now (a new connection's first look among it) has been
    read and admitted and the work it started has ended: a row's Wake-ups, and the first one it
    reads, are then its own deliveries'. Scripting the row's spare replies waits for none of it:
    they are routed."""
    read_and_admitted(fake_openai)
    until(lambda: settled(rpc))
