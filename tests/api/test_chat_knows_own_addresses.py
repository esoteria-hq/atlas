"""The chat knows the user's own addresses (`store.own_addresses`) from its first request, beside
their name: asked who one of them is, it has the answer in front of it, as Grok Bot's model finds
the user's own details in the Vault before treating an address as anyone else's
(~/code/atlas-studies/grokbot/skills/managed-served/vault/SKILL.md:3, :13)."""

import json
from collections.abc import Iterator
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.store import vault
from atlas.store.db import connect
from atlas.vault_entries import ContactDetails
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

SECOND = "dana.home@gmail.com"


@pytest.fixture
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=")
    yield


def test_a_chat_is_told_the_users_own_addresses_and_no_one_elses(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    vault_key: None,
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
    fake_openai.reply(ToolCall("SendToUser", {"content": "That's you.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, f"Who is {SECOND}?")

    [asked] = [r for r in fake_openai.requests if f"Who is {SECOND}?" in json.dumps(r["input"])]
    prompt = str(asked["instructions"])
    # The connected account's address and the Vault's "Me" are the user's, said with who the
    # user is; the Vault's other contacts are not.
    user = next(line for line in prompt.splitlines() if "Their own email addresses" in line)
    assert "dana@example.com" in user and SECOND in user
    assert "asha@example.com" not in prompt
