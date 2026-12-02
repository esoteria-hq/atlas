"""Traced tool calls: a result that says it failed is flagged though its tool said it worked."""

from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import runs, traces
from atlas.store.db import connect
from atlas.store.sessions import create_session


@pytest.fixture
def running() -> Iterator[runs.Running]:
    with closing(connect()) as database:
        create_session(database, "s1", source="chat", model="gpt-6-luna", now=1.0)
        run = runs.begin(
            database,
            session_id="s1",
            task_id=None,
            trigger="chat",
            toolset="chat",
            surface="chat",
            prompt_version=None,
            model="gpt-6-luna",
            now=1.0,
        )
        token = runs.current.set(run)
        try:
            yield run
        finally:
            runs.current.reset(token)


@pytest.mark.parametrize(
    ("output", "failed"),
    [
        ('{"error": "HubSpot refused the search."}', True),
        ('{"ok": false, "reason": "no such deal"}', True),
        ('{"success": false}', True),
        ('{"status": "failed", "detail": "timed out"}', True),
        ('{"status": "sent", "error": null}', False),
        ('{"results": []}', False),
        ("Entry added.", False),
    ],
)
def test_a_result_that_says_it_failed_is_flagged(
    running: runs.Running, output: str, failed: bool
) -> None:
    traces.tool_called(
        running.database,
        call_id="call-1",
        name="crm_search",
        arguments='{"company": "Acme"}',
        output=output,
        ok=True,
        summary="Searched the CRM",
        started_at=2.0,
        now=3.0,
    )

    [called] = traces.tool_calls(running.database, running.id)
    assert (called.ok, called.failed_in_its_result) == (True, failed)
    assert (called.arguments, called.output) == ({"company": "Acme"}, output)


def test_a_tool_that_failed_outright_is_not_also_flagged_in_its_result(
    running: runs.Running,
) -> None:
    traces.tool_called(
        running.database,
        call_id="call-1",
        name="crm_search",
        arguments="{}",
        output='{"error": "Unknown tool"}',
        ok=False,
        summary="Failed",
        started_at=2.0,
        now=3.0,
    )

    [called] = traces.tool_calls(running.database, running.id)
    assert (called.ok, called.failed_in_its_result) == (False, False)


@pytest.mark.parametrize(
    ("output", "ok", "kind"),
    [
        (
            '{"error": "Tool execution failed: ValueError: Acme is stale."}',
            False,
            "raised ValueError",
        ),
        (
            '{"error": "Gmail refused Acme\'s search.", "category": "not_permitted"}',
            False,
            "not_permitted",
        ),
        ('{"error": "Invalid tool arguments", "message": "not JSON"}', False, "invalid arguments"),
        ('{"error": "Tool \'X\' does not exist. Available tools: Y"}', False, "unknown tool"),
        ('{"error": "No source you read holds Acme\'s words."}', False, "error result"),
        ('{"ok": false, "reason": "no Acme deal"}', True, "failed in its result"),
    ],
)
def test_every_failed_tool_call_is_logged_with_its_tool_run_and_kind_never_its_words(
    running: runs.Running, caplog: pytest.LogCaptureFixture, output: str, ok: bool, kind: str
) -> None:
    # Live 2026-11-20: 104 of 227 runs had a failed tool step and the engine log named none,
    # since only a tool that raised was logged.
    with caplog.at_level("WARNING", logger="atlas.store.traces"):
        traces.tool_called(
            running.database,
            call_id="call-1",
            name="SearchEmailThreads",
            arguments='{"query": "Acme invoice"}',
            output=output,
            ok=ok,
            summary="Searched mail",
            started_at=2.0,
            now=3.0,
        )

    [line] = [r for r in caplog.records if r.levelname == "WARNING"]
    said = line.getMessage()
    assert said == f"tool SearchEmailThreads failed ({kind}) in a chat run started by chat"
    assert "Acme" not in said


def test_a_tool_call_that_worked_logs_nothing(
    running: runs.Running, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING", logger="atlas.store.traces"):
        traces.tool_called(
            running.database,
            call_id="call-1",
            name="SearchEmailThreads",
            arguments="{}",
            output='{"threads": []}',
            ok=True,
            summary="Searched mail",
            started_at=2.0,
            now=3.0,
        )
    assert [r for r in caplog.records if r.levelname == "WARNING"] == []


def test_a_failed_call_whose_run_cant_be_read_is_still_logged_and_never_raises(
    running: runs.Running, caplog: pytest.LogCaptureFixture
) -> None:
    # Writing a Trace never fails a call, nor does naming its failure in the log.
    gone = connect()
    gone.close()
    with caplog.at_level("WARNING", logger="atlas.store.traces"):
        traces.tool_called(
            gone,
            call_id="call-1",
            name="SearchEmailThreads",
            arguments="{}",
            output='{"error": "Gmail didn\'t answer."}',
            ok=False,
            summary="Failed",
            started_at=2.0,
            now=3.0,
        )
    said = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert said == [
        "tool SearchEmailThreads failed (error result) in a unknown run started by unknown"
    ]


@pytest.mark.parametrize(
    ("output", "logged"),
    [
        ('{"error": "Gmail refused the send to Acme.", "ran": true}', True),
        ('{"ran": false, "decision": "denied"}', False),
    ],
)
def test_a_card_press_that_failed_is_logged_once_final_and_one_turned_down_is_not(
    running: runs.Running, caplog: pytest.LogCaptureFixture, output: str, logged: bool
) -> None:
    with caplog.at_level("WARNING", logger="atlas.store.traces"):
        traces.card_pressed(
            running.database,
            running.id,
            call_id="card:c1:5",
            name="SendEmail",
            arguments="{}",
            output=output,
            ok=False,
            summary="Failed",
            started_at=4.0,
            now=5.0,
            final=True,
        )
    said = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    expected = ["tool SendEmail failed (error result) in a chat run started by chat"]
    assert said == (expected if logged else [])
    assert all("Acme" not in line for line in said)
