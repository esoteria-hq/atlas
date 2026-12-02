"""A chat card that expired before its expiry was kept apart from its words is still known as
expired after the upgrade, so its Always allow next time stays offered."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.api.expired_cards import expired_problem
from atlas.store import card_expiries, sessions
from atlas.store.db import MIGRATIONS, migrate, open_database
from tests.store.legacy_cards import create_legacy_card, dismiss_legacy_card

UPGRADE = "202611031900_card_expiries.sql"


@pytest.mark.no_database
def test_a_card_expired_before_the_upgrade_is_still_expired_after_it(tmp_path: Path) -> None:
    before = tmp_path / "before-card-expiries"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        sessions.create_session(database, "chat", source="chat", model="", now=1)
        # Written as the release before wrote them, without today's columns.
        expired, denied, withdrawn = (
            create_legacy_card(
                database,
                session_id="chat",
                tool_call_id=f"call-{name}",
                connection_id=None,
                account="Atlas",
                kind="auto_review.action",
                payload={"tool": "crm_change", "arguments": {}, "rule": "Update deals"},
                summary="Move the Acme pilot",
                now=1,
            )
            for name in ("expired", "denied", "withdrawn")
        )
        dismiss_legacy_card(database, expired.id, now=2, problem=expired_problem(expired))
        dismiss_legacy_card(database, denied.id, now=2, by="pressed")
        dismiss_legacy_card(database, withdrawn.id, now=2, problem="Atlas stopped this work.")
        migrate(database)

        assert card_expiries.expired(database, expired.id)
        assert not card_expiries.expired(database, denied.id)
        assert not card_expiries.expired(database, withdrawn.id)
