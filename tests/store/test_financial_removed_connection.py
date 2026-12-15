"""Financial research stops immediately when its evidence connection has been removed."""

import asyncio
from contextlib import closing
from datetime import UTC, datetime
from unittest.mock import MagicMock

from atlas.api import financial as financial_api
from atlas.source_refs import SourceRef
from atlas.store import financial
from atlas.store.db import connect
from tests.store.test_financial import NOW, prepare


def test_removed_evidence_connection_stops_card_instead_of_retrying_six_times() -> None:
    with closing(connect()) as database:
        key = prepare(database)
        assert financial.start(database, key, 1, "sess-removed", NOW)
        financial.remember(
            database,
            "sess-removed",
            "context",
            "Order email",
            NOW,
            (SourceRef(connection_id="deleted-conn-1", resource="msg-1"),),
        )
        financial.fail(
            database, "sess-removed", "Research ended without a checked assessment.", NOW
        )
        row = database.execute(
            "SELECT state, attempts, error FROM financial_cards WHERE card_key=?", (key,)
        ).fetchone()
        assert row is not None
        assert row[0] == "stopped"
        assert row[1] == 1
        assert "removed or revoked" in str(row[2])

    with closing(connect()) as database:
        key = prepare(database)
        card_id = key.removeprefix("approval:")
        database.execute(
            "UPDATE approvals SET connection_id=?, payload=? WHERE id=?",
            ("deleted-conn-2", '{"thread_id": "t-1"}', card_id),
        )
        req = financial.request(database, key)
        assert req is not None
        assert financial.start(database, key, req["revision"], "sess-precheck", NOW)
        agent = MagicMock()
        asyncio.run(
            financial_api._evaluate(  # pyright: ignore[reportPrivateUsage] - tests pre-run guard directly
                agent,
                database,
                lambda: datetime.fromtimestamp(NOW, UTC),
                "sess-precheck",
                req,
            )
        )
        agent.run.assert_not_called()
        row = database.execute(
            "SELECT state, error FROM financial_cards WHERE card_key=?", (key,)
        ).fetchone()
        assert row is not None and row[0] == "stopped"
