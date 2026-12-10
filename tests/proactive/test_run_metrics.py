"""Run counts for the server's alarms, sent to the CloudWatch agent after each look."""

import asyncio
from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas import paths
from atlas.integrations.providers import Providers
from atlas.proactive import run_metrics
from atlas.proactive.worker import AfterLook, Worker
from atlas.store import (
    environment_problems,
    notices,
    run_marks,
    runs,
    trace_outbox,
    traces,
    unread_sources,
)
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.store.usage import Usage
from tests.fakes.clock import MovableClock

START = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)


def _ran(at: datetime, ending: runs.Ending, cost: float = 0.01) -> str:
    with closing(connect()) as database:
        session_id = f"s-{at.timestamp()}"
        create_session(database, session_id, source="chat", model="gpt-6-luna", now=at.timestamp())
        run = runs.begin(
            database,
            session_id=session_id,
            task_id=None,
            trigger="chat",
            toolset="chat",
            surface="chat",
            prompt_version="v1",
            model="gpt-6-luna",
            now=at.timestamp(),
        )
        token = runs.current.set(run)
        try:
            begun = traces.begin(
                None, {"model": "gpt-6-luna"}, model="gpt-6-luna", now=at.timestamp()
            )
            traces.ended(
                begun,
                status="answered",
                output=traces.Output(),
                usage=Usage(cost_usd=cost),
                first_token_at=None,
                now=at.timestamp() + 1,
            )
        finally:
            runs.current.reset(token)
        runs.end(
            database,
            run.id,
            ending=ending,
            detail=None,
            usage=Usage(cost_usd=cost),
            now=at.timestamp() + 5,
        )
        return run.id


def _look(clock: MovableClock, publish: AfterLook) -> None:
    with closing(connect()) as database:
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[publish]).look())


def test_each_look_sends_what_ended_since_the_last_and_the_failing_streak() -> None:
    paths.config_file().write_text("profile: dana\n")
    sent: list[str] = []
    publish = run_metrics.publisher(sent.append)
    clock = MovableClock(START)
    _look(clock, publish)
    assert sent == [
        "atlas.runs_ended:0|c|#profile:dana",
        "atlas.runs_failing:0|c|#profile:dana",
        "atlas.spend_cents:0|c|#profile:dana",
        "atlas.failing_in_a_row:0|g|#profile:dana",
        "atlas.langfuse_oldest_waiting_seconds:0|g|#profile:dana",
        "atlas.langfuse_refused:0|g|#profile:dana",
        "atlas.langfuse_maybe_missing:0|c|#profile:dana",
        "atlas.gaps_unrecovered:0|c|#profile:dana",
        "atlas.environment_problems:0|c|#profile:dana",
        "atlas.sources_unread:0|g|#profile:dana",
        *(
            f"atlas.notices_refused.{provider}:0|c|#profile:dana"
            for provider in ("google", "microsoft", "slack", "linear", "webhook")
        ),
    ]
    _ran(START + timedelta(seconds=10), "answered", cost=0.25)
    _ran(START + timedelta(seconds=20), "failed")
    thumbs_down = _ran(START + timedelta(seconds=30), "answered", cost=0.10)
    with closing(connect()) as database:
        run_marks.mark(database, thumbs_down, run_marks.THUMBS, 0, now=START.timestamp())
    sent.clear()

    clock.now = START + timedelta(minutes=1)
    _look(clock, publish)

    assert sent[:4] == [
        "atlas.runs_ended:3|c|#profile:dana",
        "atlas.runs_failing:2|c|#profile:dana",
        "atlas.spend_cents:36|c|#profile:dana",
        "atlas.failing_in_a_row:2|g|#profile:dana",
    ]
    sent.clear()
    clock.now = START + timedelta(minutes=2)
    _look(clock, publish)
    assert sent[0] == "atlas.runs_ended:0|c|#profile:dana"
    assert sent[3] == "atlas.failing_in_a_row:2|g|#profile:dana"


def test_a_run_that_answered_after_a_tool_error_is_not_failing() -> None:
    paths.config_file().write_text("profile: dana\n")
    sent: list[str] = []
    publish = run_metrics.publisher(sent.append)
    clock = MovableClock(START)
    _look(clock, publish)
    recovered = _ran(START + timedelta(seconds=10), "answered")
    _ran(START + timedelta(seconds=20), "failed")
    model_error = _ran(START + timedelta(seconds=30), "answered")
    thumbs_down = _ran(START + timedelta(seconds=40), "answered")
    with closing(connect()) as database:
        run_marks.mark(database, recovered, "tool_failure", 1, now=START.timestamp())
        run_marks.mark(database, model_error, "model_error", 1, now=START.timestamp())
        run_marks.mark(database, thumbs_down, run_marks.THUMBS, 0, now=START.timestamp())
    sent.clear()

    clock.now = START + timedelta(minutes=1)
    _look(clock, publish)

    assert sent[1] == "atlas.runs_failing:3|c|#profile:dana"
    assert sent[3] == "atlas.failing_in_a_row:3|g|#profile:dana"
    newest = _ran(START + timedelta(minutes=1, seconds=10), "answered")
    with closing(connect()) as database:
        run_marks.mark(database, newest, "tool_failure", 1, now=START.timestamp())
    sent.clear()
    clock.now = START + timedelta(minutes=2)
    _look(clock, publish)
    assert sent[1] == "atlas.runs_failing:0|c|#profile:dana"
    assert sent[3] == "atlas.failing_in_a_row:0|g|#profile:dana"
    with closing(connect()) as database:
        listed = {run.id for run in run_marks.failing(database)}
    assert {recovered, newest} <= listed


def test_each_look_says_how_long_the_oldest_copy_has_waited_and_how_many_were_refused() -> None:
    paths.config_file().write_text("profile: dana\n")
    sent: list[str] = []
    publish = run_metrics.publisher(sent.append)
    _ran(START, "answered")
    _ran(START + timedelta(seconds=10), "answered")
    with closing(connect()) as database:
        first, _ = trace_outbox.due(database, now=START.timestamp() + 60, limit=2)
        trace_outbox.refuse(database, first, "Langfuse answered 400: bad", now=START.timestamp())

    _look(MovableClock(START + timedelta(hours=2)), publish)

    assert sent[4:6] == [
        "atlas.langfuse_oldest_waiting_seconds:7185|g|#profile:dana",
        "atlas.langfuse_refused:1|g|#profile:dana",
    ]


def test_each_look_counts_refused_notices_and_how_long_each_connected_app_was_silent() -> None:
    paths.config_file().write_text("profile: dana\n")
    sent: list[str] = []
    publish = run_metrics.publisher(sent.append)
    clock = MovableClock(START)
    with closing(connect()) as database:
        save_connection(
            database,
            provider="google",
            address="dana@acme.com",
            name="Dana",
            scopes=(),
            now=START.timestamp(),
        )
    _look(clock, publish)
    with closing(connect()) as database:
        for _ in range(3):
            notices.refused(
                database, "slack", "r1", "bad or stale signature", status=401, now=_at(30)
            )
    sent.clear()

    clock.now = START + timedelta(hours=1)
    _look(clock, publish)

    assert "atlas.notices_refused.slack:3|c|#profile:dana" in sent
    assert "atlas.notice_silence_seconds.gmail:3600|g|#profile:dana" in sent
    with closing(connect()) as database:
        notices.taken(database, "gmail", now=_at(3000))
    sent.clear()
    clock.now = START + timedelta(hours=2)
    _look(clock, publish)
    assert "atlas.notice_silence_seconds.gmail:4200|g|#profile:dana" in sent
    assert "atlas.notices_refused.slack:0|c|#profile:dana" in sent


def _at(seconds: float) -> float:
    return START.timestamp() + seconds


def test_each_look_says_how_many_sources_atlas_hasnt_read_for_an_hour() -> None:
    paths.config_file().write_text("profile: dana\n")
    sent: list[str] = []
    publish = run_metrics.publisher(sent.append)
    with closing(connect()) as database:
        account = save_connection(
            database,
            provider="google",
            address="dana@acme.com",
            name="Dana",
            scopes=(),
            now=START.timestamp(),
        )
        unread_sources.began(database, account.id, "mail", "Gmail", now=_at(3600))
        for calendar in ("calendar:primary", "calendar:team"):
            unread_sources.began(database, account.id, calendar, "Calendar", now=_at(3600))

    _look(MovableClock(START + timedelta(hours=1)), publish)

    assert "atlas.sources_unread:2|g|#profile:dana" in sent


def test_each_look_counts_first_reported_environment_problems_and_deduplicates_repeats() -> None:
    paths.config_file().write_text("profile: dana\n")
    sent: list[str] = []
    publish = run_metrics.publisher(sent.append)
    clock = MovableClock(START)
    _look(clock, publish)
    with closing(connect()) as database:
        report = environment_problems.ProblemReport(
            category="broken_tool",
            tool_name="SearchSlack",
            summary="SearchSlack returned HTTP 500 on every channel query.",
            toolset="round",
        )
        environment_problems.record(database, report, now=_at(10))
        environment_problems.record(database, report, now=_at(20))
    sent.clear()

    clock.now = START + timedelta(minutes=1)
    _look(clock, publish)
    assert "atlas.environment_problems:1|c|#profile:dana" in sent

    with closing(connect()) as database:
        environment_problems.record(database, report, now=_at(90))
    sent.clear()
    clock.now = START + timedelta(minutes=2)
    _look(clock, publish)
    assert "atlas.environment_problems:0|c|#profile:dana" in sent
