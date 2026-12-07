"""The usage table across its rebuilds: calls recorded before keep everything they had, and every
task the code records fits the last."""

import logging
import shutil
from contextlib import closing
from pathlib import Path
from typing import get_args

import pytest

from atlas.store.db import MIGRATIONS, connect, migrate, open_database
from atlas.store.usage import Task, Usage, cache_rates, record_usage, task_cost

ROLODEX = "202610102201_record_rolodex_reading_usage.sql"
CALL = Usage(input_tokens=100, output_tokens=20, cost_usd=0.5)


def test_calls_recorded_before_the_rolodex_are_kept_and_every_task_fits(tmp_path: Path) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < ROLODEX:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        for task in ("your_voice", "llm_wiki"):
            record_usage(
                database, "s1", task=task, model="gpt-5", usage=CALL, now=1.0, call_id=None
            )

        migrate(database)
        tasks = get_args(Task.__value__)
        for task in tasks:
            record_usage(
                database, "s1", task=task, model="gpt-5", usage=CALL, now=2.0, call_id=None
            )
        record_usage(
            database, None, task="rolodex", model="gpt-5", usage=CALL, now=3.0, call_id=None
        )
        costs = {task: task_cost(database, task) for task in tasks}

    assert {"your_voice", "llm_wiki", "rolodex"} <= set(tasks)
    assert costs["your_voice"] == costs["llm_wiki"] == 1.0
    assert costs["rolodex"] == 1.0
    assert costs["run"] == 0.5


def test_each_recorded_call_logs_how_much_of_its_input_came_from_the_cache(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="atlas.store.usage"), closing(connect()) as database:
        record_usage(
            database,
            None,
            task="title",
            model="gpt-6-luna",
            usage=Usage(input_tokens=200, cached_tokens=600, cache_write_tokens=200),
            now=1.0,
            call_id=None,
        )

    assert caplog.messages == [
        "model call title (no session): 1000 input tokens, 600 cached, 200 written (60% cached)"
    ]


def test_cache_rates_put_the_worst_cached_sessions_first_and_count_each_task() -> None:
    with closing(connect()) as database:
        for session in ("cold", "warm"):
            database.execute(
                "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
                " VALUES (?, 'chat', 'gpt-6-luna', 1.0, 1.0)",
                (session,),
            )
        calls: list[tuple[str, Task, Usage, float]] = [
            ("warm", "run", Usage(input_tokens=100, cached_tokens=900), 10.0),
            ("cold", "run", Usage(input_tokens=800, cached_tokens=200), 11.0),
            ("cold", "title", Usage(input_tokens=50), 12.0),
            ("warm", "run", Usage(input_tokens=1_000), 1.0),
        ]
        for session, task, usage, at in calls:
            record_usage(
                database, session, task=task, model="gpt-6-luna", usage=usage, now=at, call_id=None
            )
        rates = cache_rates(database, since=5.0)

    assert [
        (each.session_id, each.input_tokens, each.cached_tokens) for each in rates.sessions
    ] == [
        ("cold", 1_050, 200),
        ("warm", 1_000, 900),
    ]
    assert [
        (each.task, each.calls, each.input_tokens, each.cached_tokens) for each in rates.tasks
    ] == [
        ("title", 1, 50, 0),
        ("run", 2, 2_000, 1_100),
    ]
