"""ReportEnvironmentProblem: unattended runs record secret-free, deduplicated environment problems
into SQLite, run marks, and proactive traces without touching interactive chat."""

import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas import trace_proactive
from atlas.harness import background_run_text
from atlas.memory.store import MemoryStore
from atlas.store import environment_problems, run_marks, runs, trace_outbox
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.tools import registry
from atlas.tools.registry import ToolContext, assemble_tools, subagent_manifest
from atlas.tools.toolsets import REPORT_ENVIRONMENT_PROBLEM, TOOLSETS
from tests.fakes.clock import MovableClock

START = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


def _context(
    database: sqlite3.Connection,
    clock: MovableClock,
    *,
    session_id: str = "s-env",
) -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=database,
        clock=clock,
    )


def test_unattended_toolsets_offer_it_and_interactive_surfaces_do_not() -> None:
    unattended = (
        "routine",
        "proactive",
        "wake_up",
        "round",
        "brief",
        "connection_assessment",
        "first_discovery",
        "tidy_up",
        "rolodex_reading",
        "rolodex_check",
        "financial",
    )
    interactive_or_preview = (
        "chat",
        "compose",
        "discussion",
        "brief_discussion",
        "sign_in",
        "routine_dry_run",
        "child",
    )
    for toolset in unattended:
        assert REPORT_ENVIRONMENT_PROBLEM in TOOLSETS[toolset], toolset
        defined, _ = assemble_tools(toolset)
        assert REPORT_ENVIRONMENT_PROBLEM in {tool["name"] for tool in defined}, toolset
    for toolset in interactive_or_preview:
        assert REPORT_ENVIRONMENT_PROBLEM not in TOOLSETS[toolset], toolset


def test_subagent_manifests_withhold_it_from_task_subagents_and_give_it_to_background_runs() -> (
    None
):
    for subagent_type in ("executor", "knowledgeWork", "computerUse", "userComputerUse"):
        manifest = subagent_manifest(subagent_type)
        assert REPORT_ENVIRONMENT_PROBLEM not in manifest.gives
        assert manifest.reason(REPORT_ENVIRONMENT_PROBLEM)
    for background_type in ("routineRun", "openItemCheck", "brief", "financial"):
        assert REPORT_ENVIRONMENT_PROBLEM in subagent_manifest(background_type).gives


def _call(args: dict[str, object], ctx: ToolContext) -> dict[str, object]:
    outcome = asyncio.run(
        registry.dispatch(
            REPORT_ENVIRONMENT_PROBLEM,
            json.dumps(args),
            ctx,
            offered=frozenset({REPORT_ENVIRONMENT_PROBLEM}),
        )
    )
    assert outcome.ends_run is False
    return json.loads(outcome.output)


def test_records_deduplicates_scrubs_secrets_marks_run_and_appears_in_trace() -> None:
    clock = MovableClock(START)
    with closing(connect()) as database:
        create_session(database, "s-env", source="job", model="gpt-6-luna", now=START.timestamp())
        running = runs.begin(
            database,
            session_id="s-env",
            task_id=None,
            trigger="job",
            toolset="routine",
            surface="routine",
            prompt_version="v1",
            model="gpt-6-luna",
            now=START.timestamp(),
        )
        token = runs.current.set(running)
        try:
            ctx = _context(database, clock)
            payload: dict[str, object] = {
                "category": "broken_tool",
                "tool_name": "SearchLinear",
                "summary": (
                    "SearchLinear returned HTTP 500 with Authorization: Bearer"
                    " supersecret123 and token=abc999"
                ),
            }
            first = _call(payload, ctx)
            assert first["recorded"] is True
            assert first["deduplicated"] is False
            assert first["occurrences"] == 1

            # Repeat within one hour deduplicates into the same record.
            clock.now += timedelta(minutes=15)
            second = _call(payload, ctx)
            assert second["id"] == first["id"]
            assert second["deduplicated"] is True
            assert second["occurrences"] == 2

            # After the one-hour dedup window, a fresh incident row is opened.
            clock.now += timedelta(minutes=65)
            third = _call(payload, ctx)
            assert third["id"] != first["id"]
            assert third["deduplicated"] is False
            assert third["occurrences"] == 1
        finally:
            runs.current.reset(token)

        stored = environment_problems.listed(database, since=0)
        assert len(stored) == 2
        for problem in stored:
            assert "supersecret123" not in problem.summary
            assert "abc999" not in problem.summary
            assert "[REDACTED]" in problem.summary

        marks = run_marks.marks_of(database, running.id)
        assert marks[run_marks.ENVIRONMENT_PROBLEM] == 1
        queued = trace_outbox.due(database, now=clock().timestamp() + 1, limit=10)
        assert any(
            item.what == "score" and item.mark == run_marks.ENVIRONMENT_PROBLEM for item in queued
        )

        trace_text = trace_proactive.proactive(
            database, since=START.timestamp() - 1, until=clock().timestamp() + 1
        )
        assert "environment problem [broken_tool] (SearchLinear) x2:" in trace_text
        assert "supersecret123" not in trace_text

        # Pruning removes rows past retention; forget_all clears everything.
        environment_problems.prune(
            database, now=clock().timestamp() + environment_problems.KEEP_DAYS * 86400 + 1
        )
        assert environment_problems.listed(database, since=0) == []


def test_rejects_invalid_arguments() -> None:
    clock = MovableClock(START)
    with closing(connect()) as database:
        ctx = _context(database, clock)
        bad_category = _call({"category": "unknown", "summary": "Something failed."}, ctx)
        assert "error" in bad_category

        blank_summary = _call({"category": "broken_tool", "summary": "   "}, ctx)
        assert "error" in blank_summary


def test_background_prompts_mention_tool_only_when_offered() -> None:
    for builder in (
        background_run_text.routine_run,
        background_run_text.open_item_check,
        background_run_text.brief_run,
        background_run_text.wake_up,
        background_run_text.financial_run,
    ):
        assert REPORT_ENVIRONMENT_PROBLEM in builder([REPORT_ENVIRONMENT_PROBLEM])
        assert REPORT_ENVIRONMENT_PROBLEM not in builder([])
