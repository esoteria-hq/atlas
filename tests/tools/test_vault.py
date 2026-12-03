"""The Vault's tools in a chat run, driven through the chat WebSocket with the scripted model: a
contact saved, listed, updated and deleted; blank fields keep what is saved; logins and unknown
ids refused; no Vault without its key; and memory sending a detail the Vault holds to the Vault
instead, while a prospect's email or phone stays (docs/specs/2026-10-29-cloud-computer.md, The
Vault)."""

import asyncio
import base64
import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.memory import update_memory
from atlas.tools.registry import ToolContext
from tests.api.rpc import Rpc
from tests.api.saved_passwords import saved_password
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools.test_rolodex_page_tools import allowed, run

type Json = dict[str, Any]

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
MOM: Json = {
    "label": "Mom",
    "name": "Asha Rao",
    "addresses": ["12 Lake Road, Pune 411001"],
    "phones": ["+91 98200 12345"],
    "hint": "Gifts and flowers",
}


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


def _entry(listed: Json, label: str) -> Json:
    return next(entry for entry in listed["entries"] if entry["label"] == label)


def test_a_contact_saved_in_chat_is_listed_updated_and_deleted(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    saved, listed = run(
        fake_openai,
        rpc,
        "Send flowers to my mom at 12 Lake Road, Pune 411001",
        ("SaveVaultEntry", {"kind": "contact", "details": MOM}),
        ("ListVaultEntries", {}),
    )
    mom = _entry(listed, "Mom")
    assert mom["id"] == saved["saved"]["id"]
    assert mom["kind"] == "contact"
    assert mom["addresses"] == ["12 Lake Road, Pune 411001"]
    assert mom["phones"] == ["+91 98200 12345"]
    assert mom["emails"] == []
    assert mom["when_to_use"] == "Gifts and flowers"
    assert "Mom" in saved["message"]

    updated, relisted = run(
        fake_openai,
        rpc,
        "Mom's new number is +91 98200 99999, and add her email",
        (
            "EditVaultEntry",
            {
                "kind": "contact",
                "id": mom["id"],
                "details": {"phones": ["+91 98200 99999"], "emails": ["asha@example.com"]},
            },
        ),
        ("ListVaultEntries", {}),
    )
    assert "error" not in updated, updated
    mom_now = _entry(relisted, "Mom")
    assert mom_now["phones"] == ["+91 98200 99999"]
    assert mom_now["emails"] == ["asha@example.com"]
    assert mom_now["addresses"] == ["12 Lake Road, Pune 411001"]
    assert mom_now["name"] == "Asha Rao"

    (held,) = run(
        fake_openai,
        rpc,
        "Forget Mom's details",
        ("DeleteVaultEntry", {"kind": "contact", "id": mom["id"]}),
    )
    assert "approval_id" in held, held
    assert [each["contact"]["label"] for each in rpc.call("vault.list")["entries"]] == ["Mom"]
    deleted = allowed(fake_openai, rpc, held)
    assert "error" not in deleted, deleted
    assert rpc.call("vault.list")["entries"] == []


def test_blank_fields_in_an_update_keep_what_is_saved(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    (saved,) = run(
        fake_openai, rpc, "Save Mom", ("SaveVaultEntry", {"kind": "contact", "details": MOM})
    )
    entry_id = saved["saved"]["id"]
    updated, listed = run(
        fake_openai,
        rpc,
        "Call it the lake house",
        (
            "EditVaultEntry",
            {
                "kind": "contact",
                "id": entry_id,
                "details": {"nickname": "Lake house", "phones": [], "name": " "},
            },
        ),
        ("ListVaultEntries", {}),
    )
    assert "error" not in updated, updated
    mom = _entry(listed, "Mom")
    assert mom["nickname"] == "Lake house"
    assert mom["phones"] == ["+91 98200 12345"]
    assert mom["name"] == "Asha Rao"


def test_unknown_ids_logins_and_empty_contacts_are_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    updated, login, empty = run(
        fake_openai,
        rpc,
        "Tidy my vault",
        ("EditVaultEntry", {"kind": "contact", "id": "nope", "details": {"hint": "x"}}),
        ("SaveVaultEntry", {"kind": "login", "details": {"label": "LinkedIn"}}),
        ("SaveVaultEntry", {"kind": "contact", "details": {"label": "Home"}}),
    )
    assert "ListVaultEntries" in updated["error"]
    (held,) = run(
        fake_openai, rpc, "Tidy my vault", ("DeleteVaultEntry", {"kind": "contact", "id": "nope"})
    )
    assert "ListVaultEntries" in allowed(fake_openai, rpc, held)["error"]
    assert "error" in login
    assert "error" in empty


def test_without_its_key_atlas_offers_no_vault(
    monkeypatch: pytest.MonkeyPatch, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A chat finds the Vault's tools in its <dynamic_tool_catalog>.
    fake_openai.reply("Hi.")
    rpc.submit(rpc.call("session.create")["session_id"], "Hello")
    assert "ListVaultEntries" in _catalog(fake_openai.requests[-1])

    monkeypatch.delenv("ATLAS_VAULT_KEY")
    fake_openai.reply("Hi.")
    rpc.submit(rpc.call("session.create")["session_id"], "Hello")
    assert "ListVaultEntries" not in _catalog(fake_openai.requests[-1])


def _catalog(request: Json) -> str:
    """The <dynamic_tool_catalog> the chat's prompt lists its other tools in."""
    instructions = str(request["instructions"])
    return instructions[instructions.index("<dynamic_tool_catalog>") :]


def _remember(content: str) -> Json:
    with closing(connect()) as database:
        context = ToolContext("s-1", MemoryStore(), database)
        write = {"action": "write", "section": "Notes", "fact": content}
        return json.loads(asyncio.run(update_memory(write, context)))


@pytest.mark.parametrize(
    "content",
    [
        "Mom's mobile is +91-98200-12345.",
        "Mom lives at 12 lake road, Pune 411001.",
        "The Acme password is correct-horse-battery-9.",
    ],
)
def test_memory_sends_a_detail_the_vault_holds_to_the_vault(
    fake_openai: FakeOpenAI, rpc: Rpc, content: str
) -> None:
    run(fake_openai, rpc, "Save Mom", ("SaveVaultEntry", {"kind": "contact", "details": MOM}))
    rpc.call("vault.save_login", {"login": ACME_LOGIN})

    refused = _remember(content)

    assert refused["success"] is False
    assert "Vault" in refused["error"] and "SaveVaultEntry" in refused["error"]
    assert MemoryStore().entries("user") == []


@pytest.mark.parametrize(
    "content",
    [
        "Priya Shah (VP Sales, Globex) is priya.shah@globex.com, mobile +1 (415) 555-0134.",
        "Initech's front desk is 020 7946 0958.",
    ],
)
def test_memory_keeps_a_prospects_email_and_phone(content: str) -> None:
    noted = _remember(content)

    assert noted["success"] is True
    assert MemoryStore().entries("user") == [content]


def test_memory_may_say_a_detail_is_in_the_vault() -> None:
    noted = _remember("The user's home address is in the Vault.")

    assert noted["success"] is True
    assert MemoryStore().entries("user") == ["The user's home address is in the Vault."]


ACME_LOGIN: Json = {
    "sites": ["https://acme.com", "app.acme.com/login"],
    "username": "dana@acme.com",
    "password": "correct-horse-battery-9",
    "nickname": "Acme work",
    "hint": "Work login",
}


def test_a_login_is_listed_as_metadata_and_fill_references_never_its_values(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    saved = rpc.call("vault.save_login", {"login": ACME_LOGIN})

    (listed,) = run(fake_openai, rpc, "Sign me in to Acme", ("ListVaultEntries", {}))

    [login] = listed["entries"]
    assert login == {
        "id": saved["id"],
        "kind": "login",
        "sites": ["https://acme.com", "https://app.acme.com"],
        "nickname": "Acme work",
        "when_to_use": "Work login",
        "created_by": "user",
        "fill_references": [
            f"vault.{saved['id']}.username",
            f"vault.{saved['id']}.password",
        ],
    }
    sent = json.dumps(fake_openai.requests)
    assert "correct-horse-battery-9" not in sent
    assert "dana@acme.com" not in sent


def test_a_logins_password_username_and_sites_change_only_in_settings(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    entry_id = rpc.call("vault.save_login", {"login": ACME_LOGIN})["id"]

    *refused, hinted, listed = run(
        fake_openai,
        rpc,
        "Change my Acme password to hunter2-hunter2, and call it my main login",
        ("EditVaultEntry", {"kind": "login", "id": entry_id, "details": {"password": "hunter2-x"}}),
        ("EditVaultEntry", {"kind": "login", "id": entry_id, "details": {"username": "d@x.com"}}),
        ("EditVaultEntry", {"kind": "login", "id": entry_id, "details": {"sites": ["x.com"]}}),
        ("EditVaultEntry", {"kind": "login", "id": entry_id, "details": {"hint": "Main login"}}),
        ("ListVaultEntries", {}),
    )

    for each in refused:
        assert "Settings › Vault" in each["error"], each
    assert "error" not in hinted, hinted
    [login] = listed["entries"]
    assert login["when_to_use"] == "Main login"
    assert login["sites"] == ["https://acme.com", "https://app.acme.com"]
    assert saved_password(entry_id) == "correct-horse-battery-9"


def test_the_model_cant_remove_a_login(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    entry_id = rpc.call("vault.save_login", {"login": ACME_LOGIN})["id"]

    as_login, as_contact = run(
        fake_openai,
        rpc,
        "Forget my Acme login",
        ("DeleteVaultEntry", {"kind": "login", "id": entry_id}),
        ("DeleteVaultEntry", {"kind": "contact", "id": entry_id}),
    )

    assert "Settings › Vault" in as_login["error"]
    assert "approval_id" not in as_login
    assert "approval_id" in as_contact, as_contact
    assert "Settings › Vault" in allowed(fake_openai, rpc, as_contact)["error"]
    assert [entry["id"] for entry in rpc.call("vault.list")["entries"]] == [entry_id]


def test_the_model_hears_of_an_entry_that_wont_open_and_the_rest_still_list(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    acme = rpc.call("vault.save_login", {"login": ACME_LOGIN})
    rpc.call("vault.save", {"kind": "contact", "details": MOM})
    with closing(connect()) as database:
        database.execute("UPDATE vault_entries SET sealed=x'00' WHERE id=?", (acme["id"],))

    (listed,) = run(fake_openai, rpc, "What's in my Vault?", ("ListVaultEntries", {}))

    assert [entry["label"] for entry in listed["entries"]] == ["Mom"]
    assert "1 more can't be opened" in listed["message"]
    assert "Settings › Vault" in listed["message"]


def test_memory_keeps_nothing_while_the_vault_cant_be_checked(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    run(fake_openai, rpc, "Save Mom", ("SaveVaultEntry", {"kind": "contact", "details": MOM}))
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(32)).decode())

    refused = _remember("Mom lives at 12 lake road, Pune 411001.")

    assert refused["success"] is False
    assert "Vault can't be opened" in refused["error"]
    assert MemoryStore().entries("user") == []
