"""Settings › Vault over the wire (vault.list, vault.save, vault.update, vault.delete): contact
entries added, edited (a field may be cleared here, unlike the model's update) and removed; the
profile database never holds one in plain text; and without its key the Vault says it is
unavailable rather than keeping anything (docs/specs/2026-10-29-cloud-computer.md, The Vault)."""

import base64
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas import paths
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.api.saved_passwords import saved_password

type Json = dict[str, Any]

KEY = base64.urlsafe_b64encode(bytes(range(1, 33))).decode()
HOME: Json = {
    "label": "Home",
    "name": "Priya Raman",
    "addresses": ["221B Baker Street, London NW1 6XE"],
    "phones": ["+44 20 7946 0958"],
    "emails": ["priya.raman@example.org"],
    "hint": "Deliveries on weekends",
    "nickname": "Flat",
}


@pytest.fixture
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


@pytest.mark.usefixtures("vault_key")
def test_settings_adds_edits_and_removes_a_contact(rpc: Rpc) -> None:
    assert rpc.call("vault.list") == {"entries": []}

    saved = rpc.call("vault.save", {"kind": "contact", "details": HOME})
    assert saved["kind"] == "contact"
    assert saved["contact"] == HOME
    assert rpc.call("vault.list")["entries"] == [saved]

    edited = {**HOME, "phones": [], "addresses": ["10 Downing Street, London SW1A 2AA"]}
    changed = rpc.call("vault.update", {"id": saved["id"], "details": edited})
    assert changed["contact"] == edited
    assert changed["id"] == saved["id"]
    assert rpc.call("vault.list")["entries"] == [changed]

    assert rpc.call("vault.delete", {"id": saved["id"]}) == {"deleted": saved["id"]}
    assert rpc.call("vault.list") == {"entries": []}


@pytest.mark.usefixtures("vault_key")
def test_an_unknown_entry_or_an_empty_contact_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as unknown:
        rpc.call("vault.update", {"id": "nope", "details": HOME})
    assert unknown.value.code == RpcErrorCode.INVALID_PARAMS
    with pytest.raises(RpcError):
        rpc.call("vault.delete", {"id": "nope"})
    with pytest.raises(RpcError):
        rpc.call("vault.save", {"kind": "contact", "details": {"label": "Work"}})

    assert rpc.call("vault.list") == {"entries": []}


@pytest.mark.usefixtures("vault_key")
def test_the_database_never_holds_a_vault_detail_in_plain_text(rpc: Rpc) -> None:
    saved = rpc.call("vault.save", {"kind": "contact", "details": HOME})
    rpc.call("vault.update", {"id": saved["id"], "details": {**HOME, "name": "Priya R. Raman"}})

    stored = b"".join(
        path.read_bytes()
        for path in paths.database().parent.glob(paths.database().name + "*")
        if path.is_file()
    )
    for value in (
        "Baker Street",
        "7946 0958",
        "priya.raman@example.org",
        "Priya",
        "weekends",
        "Flat",
    ):
        assert value.encode() not in stored, value
        assert value.encode("utf-16-le") not in stored, value


def test_without_its_key_the_vault_is_unavailable(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    for method, params in (
        ("vault.list", {}),
        ("vault.save", {"kind": "contact", "details": HOME}),
    ):
        with pytest.raises(RpcError) as refused:
            rpc.call(method, params)
        assert refused.value.code == RpcErrorCode.UNAVAILABLE
        assert refused.value.message.startswith("Your Vault")


PASSWORD = "correct-horse-battery-9"
LOGIN: Json = {
    "sites": ["acme.com", "https://app.acme.com/login"],
    "username": "dana@acme.com",
    "password": PASSWORD,
    "nickname": "Acme work",
    "hint": "Work login",
}


@pytest.mark.usefixtures("vault_key")
def test_settings_adds_a_login_changes_its_password_and_removes_it(rpc: Rpc) -> None:
    saved = rpc.call("vault.save_login", {"login": LOGIN})
    assert saved["kind"] == "login"
    assert saved["contact"] is None
    assert saved["login"] == {
        "sites": ["https://acme.com", "https://app.acme.com"],
        "username": "dana@acme.com",
        "nickname": "Acme work",
        "hint": "Work login",
        "created_by": "user",
    }
    assert rpc.call("vault.list")["entries"] == [saved]
    assert saved_password(saved["id"]) == PASSWORD

    kept = {**LOGIN, "password": None, "username": "dana.r@acme.com", "hint": ""}
    renamed = rpc.call("vault.update_login", {"id": saved["id"], "login": kept})
    assert renamed["login"]["username"] == "dana.r@acme.com"
    assert renamed["login"]["hint"] == ""
    assert saved_password(saved["id"]) == PASSWORD

    rpc.call("vault.update_login", {"id": saved["id"], "login": {**kept, "password": "n3w-pass"}})
    assert saved_password(saved["id"]) == "n3w-pass"

    assert rpc.call("vault.delete", {"id": saved["id"]}) == {"deleted": saved["id"]}
    assert rpc.call("vault.list") == {"entries": []}


@pytest.mark.usefixtures("vault_key")
def test_a_login_never_reaches_the_database_or_a_listing_in_plain_text(rpc: Rpc) -> None:
    saved = rpc.call("vault.save_login", {"login": LOGIN})
    listed = rpc.call("vault.list")

    stored = b"".join(
        path.read_bytes()
        for path in paths.database().parent.glob(paths.database().name + "*")
        if path.is_file()
    )
    assert PASSWORD not in str(listed) and PASSWORD not in str(saved)
    for value in (PASSWORD, "dana@acme.com", "app.acme.com", "Work login"):
        assert value.encode() not in stored, value


@pytest.mark.usefixtures("vault_key")
def test_a_login_needs_a_site_a_username_and_a_password(rpc: Rpc) -> None:
    wrongs: list[Json] = [
        {**LOGIN, "sites": []},
        {**LOGIN, "sites": ["not a site"]},
        {**LOGIN, "username": ""},
        {**LOGIN, "password": ""},
    ]
    for wrong in wrongs:
        with pytest.raises(RpcError) as refused:
            rpc.call("vault.save_login", {"login": wrong})
        assert refused.value.code == RpcErrorCode.INVALID_PARAMS
        assert PASSWORD not in refused.value.message
    with pytest.raises(RpcError) as unknown:
        rpc.call("vault.update_login", {"id": "nope", "login": LOGIN})
    assert unknown.value.code == RpcErrorCode.INVALID_PARAMS
    assert rpc.call("vault.list") == {"entries": []}


@pytest.mark.usefixtures("vault_key")
def test_an_entry_that_wont_open_is_listed_unreadable_and_can_be_removed(rpc: Rpc) -> None:
    home = rpc.call("vault.save", {"kind": "contact", "details": HOME})
    acme = rpc.call("vault.save_login", {"login": LOGIN})
    with closing(connect()) as database:
        database.execute("UPDATE vault_entries SET sealed=x'00' WHERE id=?", (acme["id"],))

    assert rpc.call("vault.list")["entries"] == [
        home,
        {
            "id": acme["id"],
            "kind": "login",
            "contact": None,
            "login": None,
            "unreadable": True,
            "created_at": acme["created_at"],
            "updated_at": acme["updated_at"],
        },
    ]
    with pytest.raises(RpcError) as refused:
        rpc.call("vault.update_login", {"id": acme["id"], "login": LOGIN})
    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert "remove it" in refused.value.message

    assert rpc.call("vault.delete", {"id": acme["id"]}) == {"deleted": acme["id"]}
    assert rpc.call("vault.list")["entries"] == [home]


def test_another_key_leaves_the_vault_unavailable_rather_than_split(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    rpc.call("vault.save", {"kind": "contact", "details": HOME})
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(32)).decode())

    for method, params in (
        ("vault.list", {}),
        ("vault.save", {"kind": "contact", "details": HOME}),
        ("vault.save_login", {"login": LOGIN}),
    ):
        with pytest.raises(RpcError) as refused:
            rpc.call(method, params)
        assert refused.value.code == RpcErrorCode.UNAVAILABLE
        assert refused.value.message.startswith("Your Vault")


@pytest.mark.usefixtures("vault_key")
def test_no_method_shows_a_saved_password_to_anyone(rpc: Rpc) -> None:
    saved = rpc.call("vault.save_login", {"login": LOGIN})

    with pytest.raises(RpcError) as refused:
        rpc.call("vault.reveal", {"id": saved["id"]})

    assert refused.value.code == RpcErrorCode.METHOD_NOT_FOUND
    assert PASSWORD not in str(rpc.received())
