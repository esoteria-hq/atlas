"""Differential verification of `formal/vault_sealing/table.json` against real Python sealing."""

from __future__ import annotations

import base64
import json
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.integrations import tokens
from atlas.store import db, vault
from atlas.vault_entries import ContactDetails
from atlas.vault_key_needed import NO_VAULT_KEY, refuse_without_vault_key

TABLE_PATH = Path(__file__).resolve().parents[2] / "formal" / "vault_sealing" / "table.json"
TABLE: dict[str, list[dict[str, Any]]] = json.loads(TABLE_PATH.read_text(encoding="utf-8"))

KEY_A = base64.urlsafe_b64encode(bytes(range(1, 33))).decode()
KEY_B = base64.urlsafe_b64encode(bytes(range(33, 65))).decode()
BAD_KEY = "not-a-valid-32-byte-key"


@pytest.fixture(scope="module")
def migrated_db_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    template = tmp_path_factory.mktemp("vault_template") / "atlas.db"
    conn = sqlite3.connect(template)
    conn.execute("PRAGMA foreign_keys = ON")
    db.migrate(conn)
    conn.close()
    return template


def _open_seeded_db(template: Path, home: Path) -> sqlite3.Connection:
    target = home / "atlas.db"
    shutil.copy(template, target)
    conn = sqlite3.connect(target)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _set_home(monkeypatch: pytest.MonkeyPatch, home: Path, key: str | None) -> None:
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("ATLAS_HOME", str(home))
    if key is None:
        monkeypatch.delenv(tokens.VAULT_KEY_NAME, raising=False)
    else:
        monkeypatch.setenv(tokens.VAULT_KEY_NAME, key)


def _seed_contact(conn: sqlite3.Connection) -> None:
    vault.save_contact(
        conn,
        ContactDetails(
            label="Home",
            name="Dana Rivera",
            addresses=["742 Evergreen Terrace"],
            phones=["+1-555-0100"],
            emails=["dana@example.com"],
        ),
        now=100.0,
    )


def _startup_outcome(capsys: pytest.CaptureFixture[str]) -> str:
    try:
        refuse_without_vault_key()
    except SystemExit as exc:
        assert exc.code == NO_VAULT_KEY
        err = capsys.readouterr().err
        if "isn't valid" in err:
            return "refuseNotAKey"
        if "missing" in err:
            return "refuseNoKey"
        if "doesn't match" in err:
            return "refuseAnotherKey"
        raise AssertionError(f"Unexpected refusal stderr: {err!r}") from None
    return "allow"


@pytest.mark.parametrize("row", TABLE["startup"])
def test_startup_table_matches_real_vault_key_gate(
    tmp_path: Path,
    migrated_db_template: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    row: dict[str, Any],
) -> None:
    home = tmp_path / "profile"
    key_state: str = row["keyState"]
    db_readable: bool = row["dbReadable"]
    vault_sealed: bool = row["vaultHoldsSealed"]
    vault_opens: bool = row["vaultOpens"]
    has_signin: bool = row["hasSealedSignIn"]
    signin_opens: bool = row["signInOpens"]

    # Skip physically impossible combinations where a missing/malformed key claims to open.
    if key_state != "valid" and (vault_opens or signin_opens):
        return
    if not db_readable and vault_opens:
        return
    if not vault_sealed and vault_opens:
        return
    if not has_signin and signin_opens:
        return

    if db_readable:
        seed_key = KEY_A if (key_state == "valid" and vault_opens) else KEY_B
        _set_home(monkeypatch, home, seed_key)
        conn = _open_seeded_db(migrated_db_template, home)
        if vault_sealed:
            _seed_contact(conn)
        conn.close()
    elif vault_sealed:
        home.mkdir(parents=True, exist_ok=True)
        (home / "atlas.db").write_bytes(b"not a sqlite database")

    if has_signin:
        signin_key = KEY_A if (key_state == "valid" and signin_opens) else KEY_B
        _set_home(monkeypatch, home, signin_key)
        creds = paths.credentials_dir()
        creds.mkdir(parents=True, exist_ok=True)
        tokens.write_private(creds / "google.json", {"access_token": "tok"})

    runtime_key = {"missing": None, "malformed": BAD_KEY, "valid": KEY_A}[key_state]
    _set_home(monkeypatch, home, runtime_key)
    assert _startup_outcome(capsys) == row["decision"]


@pytest.mark.parametrize("row", TABLE["write"])
def test_write_private_table_matches_real_tokens(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    row: dict[str, Any],
) -> None:
    home = tmp_path / "profile"
    in_creds: bool = row["inCredsDir"]
    direct: bool = row["directChild"]
    key_valid: bool = row["keyValid"]
    existing_sealed: bool = row["existingSealed"]
    existing_opens: bool = row["existingOpens"]

    if (not in_creds and direct) or (existing_opens and (not existing_sealed or not key_valid)):
        return

    _set_home(monkeypatch, home, KEY_A)
    creds = paths.credentials_dir()
    creds.mkdir(parents=True, exist_ok=True)
    if not in_creds:
        target = tmp_path / "outside.json"
    elif not direct:
        sub = creds / "nested"
        sub.mkdir(parents=True, exist_ok=True)
        target = sub / "cred.json"
    else:
        target = creds / "cred.json"

    if existing_sealed and in_creds and direct:
        _set_home(monkeypatch, home, KEY_A if existing_opens else KEY_B)
        tokens.write_private(target, {"old": True})

    _set_home(monkeypatch, home, KEY_A if key_valid else BAD_KEY)
    try:
        tokens.write_private(target, {"fresh": True})
        allowed = True
    except (ValueError, tokens.CredentialsShut):
        allowed = False
    assert allowed is row["allowed"]


@pytest.mark.parametrize("row", TABLE["read"])
def test_read_private_table_matches_real_tokens(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    row: dict[str, Any],
) -> None:
    home = tmp_path / "profile"
    in_creds: bool = row["inCredsDir"]
    direct: bool = row["directChild"]
    is_sealed: bool = row["isSealed"]
    version_ok: bool = row["versionOk"]
    key_valid: bool = row["keyValid"]
    tag_ok: bool = row["tagAndNameOk"]

    if not in_creds and direct:
        return
    if not is_sealed and (not version_ok or not tag_ok):
        return
    if is_sealed and not key_valid and tag_ok:
        return

    _set_home(monkeypatch, home, KEY_A)
    creds = paths.credentials_dir()
    creds.mkdir(parents=True, exist_ok=True)
    if not in_creds:
        target = tmp_path / "outside.json"
        target.write_text(json.dumps({"plain": True}), encoding="utf-8")
    elif not direct:
        sub = creds / "nested"
        sub.mkdir(parents=True, exist_ok=True)
        target = sub / "cred.json"
        target.write_text(json.dumps({"plain": True}), encoding="utf-8")
    else:
        target = creds / "cred.json"
        if not is_sealed:
            target.write_text(json.dumps({"plain": True}), encoding="utf-8")
        else:
            _set_home(monkeypatch, home, KEY_A if tag_ok else KEY_B)
            tokens.write_private(target, {"secret": "ok"})
            if not version_ok:
                raw = json.loads(target.read_text(encoding="utf-8"))
                raw["v"] = 99
                target.write_text(json.dumps(raw), encoding="utf-8")

    _set_home(monkeypatch, home, KEY_A if key_valid else BAD_KEY)
    try:
        tokens.read_private(target)
        allowed = True
    except (ValueError, tokens.CredentialsShut):
        allowed = False
    assert allowed is row["allowed"]


@pytest.mark.parametrize("row", TABLE["memory"])
def test_memory_refusal_table_matches_real_vault(
    tmp_path: Path,
    migrated_db_template: Path,
    monkeypatch: pytest.MonkeyPatch,
    row: dict[str, Any],
) -> None:
    home = tmp_path / "profile"
    has_written: bool = row["hasWritten"]
    key_valid: bool = row["vaultKeyValid"]
    holds_sealed: bool = row["vaultHoldsSealed"]
    check_opens: bool = row["vaultCheckOpens"]
    holds_detail: bool = row["holdsDetail"]

    if not holds_sealed and (check_opens or holds_detail):
        return
    if not key_valid and check_opens:
        return

    seed_key = KEY_A if (key_valid and check_opens) else KEY_B
    _set_home(monkeypatch, home, seed_key)
    conn = _open_seeded_db(migrated_db_template, home)
    if holds_sealed:
        _seed_contact(conn)

    _set_home(monkeypatch, home, KEY_A if key_valid else None)
    lines: list[str] = []
    if has_written:
        lines = ["Lives at 742 Evergreen Terrace"] if holds_detail else ["Prefers concise notes"]
    refusal = vault.memory_refusal(conn, lines)
    conn.close()
    assert (refusal is None) is row["allowed"]
