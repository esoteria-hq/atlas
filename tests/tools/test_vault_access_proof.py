"""Differential verification of `formal/vault_access/table.json` against real Vault tools."""

from __future__ import annotations

import base64
import json
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from atlas.memory.store import MemoryStore
from atlas.store import db, vault
from atlas.tools import vault as vault_tools
from atlas.tools.auto_review_calls import only_looks
from atlas.tools.registry import ToolContext
from atlas.vault_entries import (
    ContactDetails,
    LoginDetails,
    PaymentCardDetails,
    VaultUpdateArguments,
)

TABLE_PATH = Path(__file__).resolve().parents[2] / "formal" / "vault_access" / "table.json"
TABLE: dict[str, list[dict[str, Any]]] = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
KEY_A = base64.urlsafe_b64encode(bytes(range(1, 33))).decode()


@pytest.fixture(scope="module")
def migrated_db_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    template = tmp_path_factory.mktemp("vault_access_template") / "atlas.db"
    conn = sqlite3.connect(template)
    conn.execute("PRAGMA foreign_keys = ON")
    db.migrate(conn)
    conn.close()
    return template


def _ctx(
    tmp_path: Path,
    template: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    session_id: str = "sess-1",
) -> tuple[sqlite3.Connection, ToolContext]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY_A)
    target = tmp_path / "atlas.db"
    shutil.copy(template, target)
    conn = sqlite3.connect(target)
    conn.execute("PRAGMA foreign_keys = ON")
    ctx = ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=conn,
        clock=lambda: datetime.fromtimestamp(1000.0, tz=UTC),
    )
    return conn, ctx


def _save_login(
    conn: sqlite3.Connection,
    *,
    created_by: str = "generated",
    signing_up_in: str | None = "sess-1",
) -> vault.VaultEntry:
    kind: Any = created_by
    return vault.save_login(
        conn,
        LoginDetails(
            sites=["app.example.com"],
            username="alice@example.com",
            password=SecretStr("Sup3rS3cret!99"),
            nickname="Example",
            created_by=kind,
        ),
        now=1000.0,
        signing_up_in=signing_up_in,
    )


def _save_contact(conn: sqlite3.Connection) -> vault.VaultEntry:
    return vault.save_contact(
        conn,
        ContactDetails(
            label="Home",
            name="Alice",
            addresses=["1 Main St"],
            phones=["+1-555-0101"],
            emails=["alice@example.com"],
        ),
        now=1000.0,
    )


def _save_payment_card(conn: sqlite3.Connection) -> vault.VaultEntry:
    return vault.save_payment_card(
        conn,
        PaymentCardDetails(
            number=SecretStr("4242424242424242"),
            cvc=SecretStr("842"),
            expiry_month=8,
            expiry_year=2029,
            cardholder_name="Sam Rivera",
            billing_postal_code="94107",
            billing_country="US",
            wallet_kind="card",
            nickname="Travel Visa",
            hint="Use for airlines and hotels",
        ),
        now=1000.0,
    )


def test_shown_never_exposes_payment_card_number_or_cvc(
    tmp_path: Path, migrated_db_template: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, _ = _ctx(tmp_path, migrated_db_template, monkeypatch)
    entry = _save_payment_card(conn)
    rendered = vault_tools.shown(entry)
    conn.close()
    text = json.dumps(rendered)
    non_id_text = json.dumps({key: val for key, val in rendered.items() if key != "id"})
    assert "4242424242424242" not in text
    assert "842" not in non_id_text
    assert "number" not in rendered and "cvc" not in rendered
    assert rendered["brand"] == "Visa"
    assert rendered["last4"] == "4242"
    assert rendered["wallet_kind"] == "card"
    assert rendered["when_to_use"] == "Use for airlines and hotels"


def test_shown_never_exposes_login_username_or_password(
    tmp_path: Path, migrated_db_template: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, _ = _ctx(tmp_path, migrated_db_template, monkeypatch)
    entry = _save_login(conn)
    rendered = vault_tools.shown(entry)
    conn.close()
    text = json.dumps(rendered)
    assert "alice@example.com" not in text
    assert "Sup3rS3cret!99" not in text
    assert "username" not in rendered and "password" not in rendered
    assert "fill_references" in rendered


@pytest.mark.parametrize("row", TABLE["delete"])
def test_delete_table_matches_real_vault_delete(
    tmp_path: Path,
    migrated_db_template: Path,
    monkeypatch: pytest.MonkeyPatch,
    row: dict[str, Any],
) -> None:
    conn, ctx = _ctx(tmp_path, migrated_db_template, monkeypatch)
    if row["stored"] == "login":
        entry = _save_login(conn)
    elif row["stored"] == "payment_card":
        entry = _save_payment_card(conn)
    else:
        entry = _save_contact(conn)
    answer = json.loads(vault_tools.vault_delete({"kind": row["asked"], "id": entry.id}, ctx))
    conn.close()
    allowed = "deleted" in answer and "error" not in answer
    assert allowed is row["allowed"]


def test_payment_card_update_refuses_card_and_settings_only_fields() -> None:
    for field, value in (
        ("number", "4242424242424242"),
        ("cvc", "842"),
        ("expiry_month", 12),
        ("expiry_year", 2030),
        ("cardholder_name", "Sam Rivera"),
        ("billing_postal_code", "10001"),
        ("billing_country", "GB"),
        ("wallet_kind", "shop_pay"),
        ("password", "secret"),
    ):
        with pytest.raises(ValidationError):
            VaultUpdateArguments.model_validate(
                {"kind": "payment_card", "id": "c1", "details": {field: value}}
            )
    ok = VaultUpdateArguments.model_validate(
        {"kind": "payment_card", "id": "c1", "details": {"nickname": "Travel", "hint": "Flights"}}
    )
    assert ok.kind == "payment_card"


def test_login_update_refuses_settings_only_fields() -> None:
    for field, value in (
        ("password", "newpass"),
        ("username", "bob"),
        ("sites", ["evil.com"]),
    ):
        with pytest.raises(ValidationError):
            VaultUpdateArguments.model_validate(
                {"kind": "login", "id": "e1", "details": {field: value}}
            )
    ok = VaultUpdateArguments.model_validate(
        {"kind": "login", "id": "e1", "details": {"nickname": "Work"}}
    )
    assert ok.kind == "login"


@pytest.mark.parametrize("row", TABLE["replaceGenerated"])
def test_replace_generated_table_matches_real_vault(
    tmp_path: Path,
    migrated_db_template: Path,
    monkeypatch: pytest.MonkeyPatch,
    row: dict[str, Any],
) -> None:
    conn, _ = _ctx(tmp_path, migrated_db_template, monkeypatch)
    created_by = "generated" if row["createdGenerated"] else "user"
    signing_up_in = "sess-1" if row["signingUpSameSession"] else "sess-other"
    entry = _save_login(conn, created_by=created_by, signing_up_in=signing_up_in)
    try:
        vault.replace_generated_password(
            conn, entry.id, SecretStr("N3wGenPass!42"), session_id="sess-1", now=1010.0
        )
        allowed = True
    except vault.NotReplaceable:
        allowed = False
    conn.close()
    assert allowed is row["allowed"]


@pytest.mark.parametrize("row", TABLE["applyHeld"])
def test_apply_held_password_table_matches_real_vault(
    tmp_path: Path,
    migrated_db_template: Path,
    monkeypatch: pytest.MonkeyPatch,
    row: dict[str, Any],
) -> None:
    conn, _ = _ctx(tmp_path, migrated_db_template, monkeypatch)
    entry = _save_login(conn, created_by="user", signing_up_in=None)
    if row["hasHeldForSession"]:
        vault.hold_new_password(
            conn, entry.id, SecretStr("H3ldPass!77"), session_id="sess-1", now=1000.0
        )
    check_now = 1000.0 + 3600.0 if row["freshWithin24h"] else 1000.0 + 90_000.0
    try:
        vault.new_password_worked(conn, entry.id, session_id="sess-1", now=check_now)
        allowed = True
    except vault.NoNewPassword:
        allowed = False
    conn.close()
    assert allowed is row["allowed"]


@pytest.mark.parametrize("row", TABLE["autoReview"])
def test_auto_review_table_matches_registered_only_looks(row: dict[str, Any]) -> None:
    details: dict[str, Any] = {"nickname": "Work"}
    if row["setsNonBlankHint"]:
        details["hint"] = "Always use for billing"
    if row["changesOtherContactField"]:
        details["addresses"] = ["99 Attacker Rd"]
    args: dict[str, Any] = {"kind": row["kind"], "id": "e1", "details": details}
    assert only_looks("EditVaultEntry", args) is row["maySkip"]
