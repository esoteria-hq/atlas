"""A tool's write, an Auto Review card's action and a card asking to use an app on the user's Mac
are carried out by the run that made them (`api/approval_cards._carry_out`,
`tools/receipt_execution`) or carried on in it, never by `approvals.execute`: reaching it with one
refuses at once, naming the kind, and touches no connection, where it used to take an email's
path (.scratch/card-kinds/issues/02, Comments)."""

from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.approvals import approvals
from atlas.card_kinds import CardKind
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.providers import providers_from_config
from atlas.store import approvals as cards
from atlas.store.db import connect
from atlas.store.sessions import create_session

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 5, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize("kind", ["tool.action", "auto_review.action", "mac_app.use"])
async def test_a_card_its_run_carries_out_is_refused_here_by_its_kind(kind: CardKind) -> None:
    with closing(connect()) as database:
        create_session(database, "chat", source="chat", model="test", now=NOW.timestamp())
        card = cards.create_card(
            database,
            session_id="chat",
            tool_call_id="call-1",
            connection_id=None,
            account="Linear",
            kind=kind,
            payload={"tool": "CreateIssue", "arguments": {}, "app": "Linear"},
            summary="Make a Linear issue",
            now=NOW.timestamp(),
        )
        approved = cards.start_sending(database, card.id, card.payload, now=NOW.timestamp())
        assert approved is not None
        providers = providers_from_config()
        try:
            with pytest.raises(approvals.CarriedByItsRun, match=kind):
                await approvals.execute(
                    approved, Using(database, providers, lambda: NOW), Devices(database)
                )
        finally:
            await providers.aclose()

        stored = cards.find_card(database, card.id)
        assert stored is not None and stored.status == "sending"
