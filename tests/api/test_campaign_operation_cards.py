"""A campaign operation that waits on its card ends with that card: a card the user dismisses
leaves no operation waiting for good, so the campaign can finish and its next correction is taken
(`campaign_progress.finished`; .scratch/dune-lockdown/issues/08-a-dismissed-card-leaves-its-
campaign-operation-waiting.md)."""

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.background_loops import BackgroundLoops
from atlas.api.card_publications import CardPublications
from atlas.api.live_sessions import LiveSessions
from atlas.campaign_types import parse_plan
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.providers import Providers
from atlas.store import (
    approvals,
    campaign_cards,
    campaign_operations,
    campaigns,
    checkpoints,
    sessions,
    tasks,
)
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers
from tests.fakes.clock import MovableClock

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 14, 9, 0, tzinfo=UTC)
PLAN = {
    "name": "Q1 renewals",
    "mode": "draft",
    "audience": "Heads of sales at Series B SaaS",
    "desired_count": 20,
}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def _correct(
    database: sqlite3.Connection, task: tasks.Task, campaign_id: str, lead: str
) -> dict[str, object]:
    campaign = campaigns.find(database, campaign_id)
    assert campaign is not None
    return campaign_operations.begin(
        database,
        campaign,
        task,
        checkpoints.revision(database, task),
        "EditInstantlyCampaignQueue",
        {"method": "patchLead", "lead_id": lead},
        (),
        now=NOW.timestamp(),
        historical=True,
    )


@pytest.mark.xfail(
    strict=True, reason="settle_card ends only a sent, failed or unknown card's operation (08)"
)
async def test_a_correction_whose_card_the_user_dismissed_holds_back_no_later_correction(
    database: sqlite3.Connection,
) -> None:
    now = NOW.timestamp()
    sessions.create_session(database, "chat", source="chat", model="gpt-6-luna", now=now)
    message = sessions.add_message(database, "chat", sessions.Message("user", "Fix it"), now=now)
    task = tasks.begin(
        database,
        session_id="chat",
        message_id=message,
        instruction="Fix the campaign's wording",
        trigger="chat",
        toolset="chat",
        owner="engine",
        now=now,
    )
    made = campaigns.create(
        database, task, parse_plan(PLAN), {}, checkpoints.revision(database, task), now=now
    )
    first = _correct(database, task, made.id, "lead-1")
    card = approvals.create_card(
        database,
        session_id="chat",
        tool_call_id=str(first["call_id"]),
        connection_id=None,
        account="vivek@example.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Q1", "body": "Hi Priya."},
        summary="Correct Priya's lead",
        now=now,
    )
    campaign_cards.bind(database, card.id, task.id)
    operation = str(first["operation_id"])
    assert campaign_operations.finish(database, operation, {"approval_id": card.id}, now=now) == (
        "waiting"
    )

    loops = BackgroundLoops()
    clock = MovableClock(NOW)
    live = LiveSessions(numbers=StoredEventNumbers(database), clock=clock)
    publications = CardPublications(database, live, clock)
    live.approvals = publications
    desk = ApprovalDesk(
        Using(database, Providers(), clock),
        publications,
        Devices(database, clock),
        rolodex_written=lambda: None,
        one_offs=loops.one_offs,
    )
    desk.dismiss(card.id, by="pressed")
    await asyncio.sleep(0)

    (status,) = database.execute(
        "SELECT status FROM campaign_operations WHERE id=?", (operation,)
    ).fetchone()
    assert status != "waiting", "the dismissed card's operation still waits on it"
    _correct(database, task, made.id, "lead-2")
