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
