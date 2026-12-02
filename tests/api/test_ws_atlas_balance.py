"""The rep's Atlas balance over /ws (`balance.read`): the $1,000.00 testing grant on every Profile,
new or migrated before the grant existed, and Atlas's own internal cost records never moving it."""

import shutil
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.store import db
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

ONE_THOUSAND_DOLLARS = 1_000_000_000  # in millionths of a dollar

# The first migration that knows the Atlas balance: a Profile migrated before it has none.
BALANCE_ARRIVES = "202610151900"


def grant_only(balance: dict[str, Any]) -> None:
    entries: list[dict[str, Any]] = balance["entries"]
    assert [(e["kind"], e["amount_micro_usd"], e["quote_id"]) for e in entries] == [
        ("grant", ONE_THOUSAND_DOLLARS, None)
    ]
    assert balance["available_micro_usd"] == ONE_THOUSAND_DOLLARS
    assert balance["held_micro_usd"] == 0


def test_a_new_profile_starts_with_the_testing_grant(rpc: Rpc) -> None:
    grant_only(rpc.call("balance.read"))


@pytest.fixture
def profile_before_the_balance(tmp_path: Path) -> Iterator[None]:
    """This Profile's database as a release before the Atlas balance left it."""
    previous = tmp_path / "before-the-balance"
    previous.mkdir()
    for migration in db.MIGRATIONS.glob("*.sql"):
        if migration.name < BALANCE_ARRIVES:
            shutil.copy(migration, previous / migration.name)
    shutil.copy(db.MIGRATIONS / "batches.json", previous / "batches.json")
    with closing(db.open_database()) as connection:
        db.migrate(connection, previous)
        tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_master")}
        assert not any("balance" in name for name in tables)
    yield


@pytest.mark.no_database
def test_a_profile_migrated_before_gets_the_grant_once(
    profile_before_the_balance: None, rpc: Rpc
) -> None:
    assert paths.database().exists()
    grant_only(rpc.call("balance.read"))
    with closing(db.connect()) as again:
        assert db.migrate(again) == []
    grant_only(rpc.call("balance.read"))


@pytest.fixture
def paid_web_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test-key")


def test_internal_cost_reservations_never_move_the_atlas_balance(
    paid_web_key: None, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    paths.config_file().write_text("execution:\n  tavily_credit_usd: 10\n")
    fake_openai.reply(ToolCall("WebSearch", {"query": "Acme"}))
    fake_openai.reply("Research complete.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    task = rpc.call("task.list")["tasks"][0]
    assert rpc.call("cost.read", {"task_id": task["id"]})["reserved_or_uncertain_usd"] == 10
    grant_only(rpc.call("balance.read"))
