"""The usage table across its rebuilds: calls recorded before keep everything they had, and every
task the code records fits the last."""

from contextlib import closing

from atlas.store.db import connect
from atlas.store.usage import Task, Usage, cache_rates, record_usage

ROLODEX = "202610102201_record_rolodex_reading_usage.sql"
CALL = Usage(input_tokens=100, output_tokens=20, cost_usd=0.5)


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
