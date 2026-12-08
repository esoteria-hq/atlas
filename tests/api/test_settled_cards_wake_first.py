"""A chat card's outcome reaches Atlas before any window hears the card settled, so nothing the
user does next lands between the two. A send that ended unknown is shown at once, as Atlas checks
whether it went, and wakes Atlas only once that look is over (formal/chat_cards)."""

import asyncio
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime
from typing import Literal

import pytest

from atlas.api import approval_cards
from atlas.api.approval_cards import ApprovalDesk
from atlas.api.background_loops import BackgroundLoops
from atlas.api.card_publications import CardPublications
from atlas.api.contracts.approvals import ApprovalDecideParams, CardRateLimited
from atlas.api.live_sessions import LiveSessions
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.providers import Providers
from atlas.store import approvals, sessions
from atlas.store.approvals import Card
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 14, 9, 0, tzinfo=UTC)
type Step = tuple[Literal["woke", "published", "looked"], str]


class _Heard(CardPublications):
    def __init__(self, database: sqlite3.Connection, steps: list[Step]) -> None:
        clock = MovableClock(NOW)
        live = LiveSessions(numbers=StoredEventNumbers(database), clock=clock)
        super().__init__(database, live, clock)
        live.approvals = self
        self._database, self._steps = database, steps

    def update(self, card_id: str, *, retry: CardRateLimited | None = None) -> None:
        card = approvals.find_card(self._database, card_id)
        assert card is not None
        self._steps.append(("published", card.status))
        super().update(card_id, retry=retry)


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> list[Step]:
    """What Atlas and the windows heard, and each look for whether a send went, in order."""
    steps: list[Step] = []
    look_for_sent = approval_cards.site_sends.look_for_sent

    async def looked(card: Card, using: Using) -> bool:
        steps.append(("looked", card.status))
        return await look_for_sent(card, using)

    monkeypatch.setattr(approval_cards.site_sends, "look_for_sent", looked)
    return steps


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        sessions.create_session(
            database, "chat", source="chat", model="gpt-6-luna", now=NOW.timestamp()
        )
        yield database


def _desk(
    database: sqlite3.Connection, steps: list[Step], ends: Literal["sent", "unknown"]
) -> ApprovalDesk:
    async def carry_out(card: Card, _stopped: asyncio.Event) -> Card:
        done = approvals.finish(database, card.id, ends)
        assert done is not None
        return done

    def wake(cards: Sequence[Card]) -> None:
        steps.extend(("woke", card.status) for card in cards)

    clock = MovableClock(NOW)
    return ApprovalDesk(
        Using(database, Providers(), clock),
        _Heard(database, steps),
        Devices(database, clock),
        rolodex_written=lambda: None,
        execute_action=carry_out,
        wake=wake,
        one_offs=BackgroundLoops().one_offs,
    )


def _card(database: sqlite3.Connection) -> Card:
    return approvals.create_card(
        database,
        session_id="chat",
        tool_call_id="call-1",
        connection_id=None,
        account="hubspot-1",
        kind="tool.action",
        payload={"tool": "crm_change", "arguments": {}, "reason": "Nobody asked for this."},
        summary="Move the Acme pilot to Contract sent",
        now=NOW.timestamp(),
    )


async def _once_quiet(steps: list[Step], count: int) -> list[Step]:
    """The steps once `count` have come and nothing more follows."""
    await asyncio.to_thread(until, lambda: len(steps) >= count)
    assert await asyncio.to_thread(quiet_for, 0.5, lambda: len(steps) > count), steps
    return steps


async def test_a_deny_wakes_atlas_before_any_window_hears_the_card_denied(
    database: sqlite3.Connection, steps: list[Step]
) -> None:
    desk = _desk(database, steps, "sent")
    card = _card(database)

    desk.decide(ApprovalDecideParams(approval_id=card.id, decision="dismiss", by="pressed"))

    assert await _once_quiet(steps, 2) == [("woke", "dismissed"), ("published", "dismissed")]


async def test_an_allow_that_went_wakes_atlas_before_any_window_hears_it_went(
    database: sqlite3.Connection, steps: list[Step]
) -> None:
    desk = _desk(database, steps, "sent")
    card = _card(database)

    desk.decide(ApprovalDecideParams(approval_id=card.id, decision="approve", by="pressed"))

    assert await _once_quiet(steps, 4) == [
        ("published", "sending"),
        ("woke", "sent"),
        ("published", "sent"),
        ("looked", "sent"),
    ]


async def test_a_send_that_ended_unknown_shows_at_once_and_wakes_atlas_after_the_look(
    database: sqlite3.Connection, steps: list[Step]
) -> None:
    desk = _desk(database, steps, "unknown")
    card = _card(database)

    desk.decide(ApprovalDecideParams(approval_id=card.id, decision="approve", by="pressed"))

    assert await _once_quiet(steps, 4) == [
        ("published", "sending"),
        ("published", "unknown"),
        ("looked", "unknown"),
        ("woke", "unknown"),
    ]
