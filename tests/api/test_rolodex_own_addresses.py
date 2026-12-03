"""The user is never a contact: an address that is theirs (a connected account, a send-as address,
the Vault contact they keep as "Me", or one the Rolodex's reading ruled theirs) is on no list of
people to read, so the first fill finishes, and is the user's wherever Atlas asks who the user is
(`store.own_addresses`)."""

from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import own_addresses, vault
from atlas.store import rolodex_to_read as to_read
from atlas.store.db import connect
from atlas.vault_entries import ContactDetails
from tests.api.google_accounts import connect_google
from tests.api.rolodex_readings import log_heading, readings, wait_until
from tests.api.rolodex_readings import to_read as listed
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail

SECOND = "dana.home.example@gmail.com"
VAULT_KEY = "FakeVaultKey1ForTestsOnlyFakeVaultKey1ForT0="


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 10, 9, 3, 0, tzinfo=UTC))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rolodex_readings", "rolodex_envelopes"}}


@pytest.fixture
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", VAULT_KEY)
    yield


def mail_from_second_address(fake_google: FakeGoogle) -> None:
    fake_google.mailbox("dana@example.com").add(
        Mail(
            "t-note",
            sender=f"Dana Reyes <{SECOND}>",
            to="dana@example.com",
            subject="Call times",
            received=int(datetime(2026, 10, 7, 9, 0, tzinfo=UTC).timestamp() * 1000),
        )
    )


def waiting() -> int:
    with closing(connect()) as database:
        return to_read.waiting(database)


def test_an_address_the_reading_rules_the_users_own_is_read_once_and_is_the_users_from_then_on(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI
) -> None:
    mail_from_second_address(fake_google)
    fake_openai.reply(
        ToolCall("ReadEmailThread", {"thread_id": "t-note", "account": "dana@example.com"})
    )
    fake_openai.reply(log_heading(f"{SECOND}: the user's own second address", kind="own"))
    fake_openai.reply("Read the user's second address.")

    connect_google(rpc, browser, fake_google, "dana@example.com")

    wait_until(lambda: listed() == [(SECOND, "not_kept", 0, 0)])
    # The reading is told how to rule an address the user's own.
    assert "`own | <address>: <why>`" in readings(fake_openai)[0]
    assert SECOND in rpc.call("rep.get")["addresses"]  # allow-word: rep (the method's name)
    with closing(connect()) as database:
        # New mail from it later never puts it back on the list.
        database.execute("UPDATE rolodex_to_read SET last_at = last_at + 86400, kept_at = 1")
        database.commit()
    assert waiting() == 0


def test_the_vault_contact_the_user_keeps_as_me_is_the_user(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, vault_key: None
) -> None:
    connect_google(rpc, browser, fake_google, "dana@example.com")
    with closing(connect()) as database:
        vault.save_contact(
            database, ContactDetails(label="Me", name="Dana Reyes", emails=[SECOND]), now=1.0
        )
        vault.save_contact(
            database, ContactDetails(label="Mom", emails=["asha@example.com"]), now=1.0
        )
        database.commit()
        assert own_addresses.of_the_user(database) == {"dana@example.com", SECOND}
