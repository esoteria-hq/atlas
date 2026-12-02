"""The gate before a consequential tool call is code, never a model: a call runs while its task
still owns its run, and a card Atlas made for sales work runs without the user's click only when
it is a CRM edit, an app change its app says needs no card, a correction to or the launch draft of
a campaign Atlas runs, or an effect the paid quote covers."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.harness import request_scope
from atlas.memory.store import MemoryStore
from atlas.store import tasks
from atlas.store.db import connect
from atlas.tools.registry import ToolContext
from tests.store.work_origins import NOW, asked, run_of, saved_routine, woken

pytestmark = pytest.mark.anyio


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def _context(database: sqlite3.Connection, task: tasks.Task) -> ToolContext:
    return ToolContext(
        task.session_id,
        MemoryStore(),
        database,
        task=task,
        tool_call_id="c1",
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


async def _check(
    database: sqlite3.Connection, task: tasks.Task, name: str, arguments: dict[str, Any]
) -> str | bool | None:
    return await request_scope.check(name, arguments, _context(database, task))


async def test_a_wake_up_prepares_a_reply_card_without_being_refused(
    database: sqlite3.Connection,
) -> None:
    wake_up = woken(database, "Kush asked for an intro call this week")

    reply = {"account": "rep@acme.com", "to": ["kush@brace.so"], "body": "Friday works."}

    assert await _check(database, wake_up, "email_send", reply) is False


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("UpdateOpenItems", {"action": "add", "text": "Reply to Kush"}),
        ("CreateLinearComment", {"fields": {"issueId": "i1", "body": "Typed cards, please."}}),
        ("EditCalendarEvent", {"action": "respond", "response": "declined"}),
        ("EditCrmRecord", {"connection": "hubspot-1", "record": "deal 1", "stage": "won"}),
        (
            "routine",
            {"action": "create", "instruction": "Check for Kush's reply", "at": "tomorrow"},
        ),
    ],
)
async def test_atlas_initiated_work_is_never_refused_by_a_judgement(
    database: sqlite3.Connection, name: str, arguments: dict[str, Any]
) -> None:
    wake_up = woken(database, "A change in Linear")

    assert await _check(database, wake_up, name, arguments) is False


async def test_a_call_from_a_task_that_lost_its_run_is_refused(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Move Acme to Won in HubSpot")
    tasks.finish(database, request, "completed", now=NOW + 1)

    refusal = await _check(database, request, "EditCrmRecord", {"record": "deal 1"})

    assert refusal == "This task no longer owns its execution."


@pytest.mark.parametrize("kind", ["crm.change", "owned campaign correction"])
async def test_a_campaigns_own_record_keeping_runs_without_a_click(
    database: sqlite3.Connection, kind: str
) -> None:
    request = asked(database, "Run the Q4 campaign")

    made = {"kind": kind, "effect": {"action": "create missing campaign contact"}}

    assert await _check(database, request, "stacked_sales_action", made) is False


async def test_an_app_change_its_app_says_needs_no_card_runs_without_a_click(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "File an issue in acme/private: signup fails")

    made = {"kind": "tool.action", "effect": {"tool": "RunAppAction"}}

    assert await _check(database, request, "stacked_sales_action", made) is False


@pytest.mark.parametrize("launching", [True, False])
async def test_only_a_launching_campaigns_paused_draft_runs_without_a_click(
    database: sqlite3.Connection, launching: bool
) -> None:
    request = asked(database, "Launch the Q4 campaign")
    context = _context(database, request)
    if launching:
        context = replace(context, campaign_leads={"priya@acme.com": {"name": "Priya"}})

    made = {"kind": "tool.action", "effect": {"tool": "CreateInstantlyCampaign"}}

    assert await request_scope.check("stacked_sales_action", made, context) is not launching


@pytest.mark.parametrize(
    "kind", ["credits.spend", "email.send", "app.launch", "instantly.send", "tool.action"]
)
async def test_a_made_card_no_quote_covers_waits_for_the_users_click(
    database: sqlite3.Connection, kind: str
) -> None:
    run = run_of(database, saved_routine(database, "Weekly prospects"))

    made = {"kind": kind, "effect": {"to": ["priya@acme.com"]}}

    assert await _check(database, run, "stacked_sales_action", made) is True
