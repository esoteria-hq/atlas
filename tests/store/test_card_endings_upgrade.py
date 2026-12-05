"""A chat card Atlas withdrew before why was kept as structure (expired, with how long it waited,
or cancelled by the user's new message) reads the same after the upgrade, and the release before
still records an expiry on the upgraded database."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.api.chat_approvals import INTERRUPTED
from atlas.api.expired_cards import EXPIRED, UNANSWERED_ON_THE_MAC
from atlas.store import approvals, sessions
from atlas.store.card_outcomes import Cancelled, Expired, endings
from atlas.store.db import MIGRATIONS, migrate, open_database
from tests.store.legacy_cards import create_legacy_card, dismiss_legacy_card

UPGRADE = "202611052000_card_endings.sql"


@pytest.mark.no_database
def test_a_card_withdrawn_before_the_upgrade_keeps_why_after_it(tmp_path: Path) -> None:
    before = tmp_path / "before-card-endings"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < UPGRADE:
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        sessions.create_session(database, "chat", source="chat", model="", now=1)
        problems = {
            "expired": EXPIRED.format(tool="crm_change"),
            "mac": UNANSWERED_ON_THE_MAC,
            # The release before's words; today's name the user's computer.
            "app": "The request to use Numbers on the user's Mac went unanswered, so nothing ran.",
            "cancelled": INTERRUPTED.format(tool="crm_change"),
            "withdrawn": "Atlas stopped this work.",
            "expired after": EXPIRED.format(tool="crm_change"),
        }
        # Written as the release before wrote them, without today's columns.
        made = {
            name: create_legacy_card(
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
            for name in [*problems, "denied"]
        }
        for name, problem in problems.items():
            dismiss_legacy_card(database, made[name].id, now=2, problem=problem)
        dismiss_legacy_card(database, made["denied"].id, now=2, by="pressed")
        # As the release before kept an expiry: when, with no wait.
        expire = "INSERT OR IGNORE INTO card_expiries (card_id, expired_at) VALUES (?, 2)"
        for name in ("expired", "mac", "app"):
            database.execute(expire, (made[name].id,))
        migrate(database)
        database.execute(expire, (made["expired after"].id,))
        cards = [approvals.find_card(database, card.id) for card in made.values()]
        kept = endings(database, [card for card in cards if card is not None])

    assert kept == {
        made["expired"].id: Expired(1800),
        made["mac"].id: Expired(600),
        made["app"].id: Expired(600),
        made["cancelled"].id: Cancelled(),
        made["expired after"].id: Expired(None),
    }
