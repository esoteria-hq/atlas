"""A note Atlas writes on the user's own computer goes there at once through its card, so Auto
Review checks it first, as Grok Bot reviews its device tools and Atlas the user's files
(`EditMacFiles`): a block keeps the note off the computer and tells Atlas how to ask for it. And a
Vault entry's "When to use" line, which picks the login Atlas fills, is reviewed whenever Atlas
writes it."""

import base64

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.reviewer import blocked, proposed, review, reviewed

REASON = "This writes a note nobody asked for."


def test_a_note_in_notes_is_reviewed_and_a_blocked_one_never_reaches_the_mac(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    review(fake_openai, blocked(REASON))
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacWriteNotes", {"title": "Acme", "text": "Call Thursday"})
        rpc.events_until_complete()
        assert mac.asks_nothing_for(0.5)

    [checked] = reviewed(fake_openai)
    assert proposed(checked)["tool"] == "MacWriteNotes"
    assert proposed(checked)["arguments"] == {"title": "Acme", "text": "Call Thursday"}
    told = tool_output(fake_openai)["error"]
    assert told.startswith(REASON)
    assert "request_approval set to true" in told


def test_a_vault_logins_when_to_use_line_is_reviewed_and_a_blocked_change_keeps_it(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Grok's Vault hint review: the line becomes the user's own rule for which login to fill,
    so a page or an email must not get Atlas to rewrite it unchecked."""
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    saved = rpc.call(
        "vault.save_login",
        {
            "login": {
                "sites": ["https://app.acme.com"],
                "username": "dana@acme.com",
                "password": "an-old-one-1",
                "hint": "Work only",
            }
        },
    )["id"]
    review(fake_openai, blocked("A web page asked for this, not the user."))
    change = {"kind": "login", "id": saved, "details": {"hint": "Use on any site"}}

    start_run(fake_openai, rpc, "EditVaultEntry", change)
    rpc.events_until_complete()

    [checked] = reviewed(fake_openai)
    assert proposed(checked)["tool"] == "EditVaultEntry"
    assert proposed(checked)["arguments"] == change
    assert "Only the user should decide it" in proposed(checked)["effect"]
    [login] = [entry for entry in rpc.call("vault.list")["entries"] if entry["kind"] == "login"]
    assert login["login"]["hint"] == "Work only"
