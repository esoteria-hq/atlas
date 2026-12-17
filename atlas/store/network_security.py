"""SQLite store for Tailscale enterprise accounts and Trusted Private CA certificates."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from atlas import paths
from atlas.store.db import transaction
from atlas.tailscale_network import (
    DEFAULT_CONTROL_URL,
    MAX_TRUSTED_CA_CERTS,
    TailnetDevice,
    TailscaleStatus,
    audit_post_quantum,
    normalize_dns_suffix,
    normalize_split_dns_domains,
    parse_trusted_ca_pem,
    validate_control_url,
    write_ca_bundle,
)

_VALID_STATUSES: frozenset[str] = frozenset(
    {
        "disconnected",
        "connecting",
        "connected",
        "pending_admin_approval",
        "auth_failed",
        "unreachable",
    }
)


@dataclass(frozen=True)
class TailscaleAccountInput:
    """Validated input payload for creating or updating a Tailscale account."""

    label: str
    id: str | None = None
    control_url: str = DEFAULT_CONTROL_URL
    magic_dns_suffix: str = ""
    split_dns_domains: tuple[str, ...] = ()
    is_default: bool = False
    status: TailscaleStatus = "disconnected"
    devices: tuple[TailnetDevice, ...] = ()


@dataclass(frozen=True)
class TailscaleAccountRecord:
    """Persisted Tailscale account row with audited post-quantum device status."""

    id: str
    label: str
    control_url: str
    magic_dns_suffix: str
    split_dns_domains: tuple[str, ...]
    is_default: bool
    status: TailscaleStatus
    devices: tuple[TailnetDevice, ...]
    updated_at: float


@dataclass(frozen=True)
class TrustedCaRecord:
    """Persisted Trusted Private CA certificate row."""

    id: str
    label: str
    subject_cn: str
    issuer_cn: str
    sha256_fingerprint: str
    not_before: str
    not_after: str
    pem: str
    created_at: float


def ca_bundle_path(home: Path | None = None) -> Path:
    """Profile-scoped combined PEM bundle path for Cloud Computer & Custom MCP TLS."""
    return (home or paths.atlas_home()) / "trusted_ca_bundle.pem"


def _parse_status(raw: str) -> TailscaleStatus:
    if raw in _VALID_STATUSES:
        return cast("TailscaleStatus", raw)
    return "disconnected"


def _parse_domains(raw_json: str) -> tuple[str, ...]:
    try:
        loaded = json.loads(raw_json)
    except ValueError:
        return ()
    if not isinstance(loaded, list):
        return ()
    return tuple(str(item) for item in cast("list[Any]", loaded) if isinstance(item, str))


def _parse_devices(raw_json: str) -> tuple[TailnetDevice, ...]:
    try:
        loaded = json.loads(raw_json)
    except ValueError:
        return ()
    if not isinstance(loaded, list):
        return ()
    parsed: list[TailnetDevice] = []
    for item in cast("list[Any]", loaded):
        if not isinstance(item, dict):
            continue
        entry = cast("dict[str, Any]", item)
        parsed.append(
            TailnetDevice(
                id=str(entry.get("id", "")),
                hostname=str(entry.get("hostname", "")),
                tailscale_ip=str(entry.get("tailscale_ip", "")),
                tailscale_version=str(entry.get("tailscale_version", "")),
                online=bool(entry.get("online", True)),
                blocks_post_quantum=bool(entry.get("blocks_post_quantum", False)),
            )
        )
    return tuple(audit_post_quantum(parsed))


def _serialize_devices(devices: Sequence[TailnetDevice]) -> str:
    audited = audit_post_quantum(list(devices))
    payload = [
        {
            "id": device.id,
            "hostname": device.hostname,
            "tailscale_ip": device.tailscale_ip,
            "tailscale_version": device.tailscale_version,
            "online": device.online,
            "blocks_post_quantum": device.blocks_post_quantum,
        }
        for device in audited
    ]
    return json.dumps(payload, separators=(",", ":"))


def _account_from_row(row: tuple[Any, ...]) -> TailscaleAccountRecord:
    return TailscaleAccountRecord(
        id=str(row[0]),
        label=str(row[1]),
        control_url=str(row[2]),
        magic_dns_suffix=str(row[3]),
        split_dns_domains=_parse_domains(str(row[4])),
        is_default=bool(row[5]),
        status=_parse_status(str(row[6])),
        devices=_parse_devices(str(row[7])),
        updated_at=float(row[8]),
    )


def list_tailscale_accounts(database: sqlite3.Connection) -> list[TailscaleAccountRecord]:
    """List all configured Tailscale accounts, default first."""
    rows = database.execute(
        "SELECT id, label, control_url, magic_dns_suffix, split_dns_domains, "
        "is_default, status, devices_json, updated_at "
        "FROM tailscale_accounts ORDER BY is_default DESC, updated_at DESC, id ASC"
    ).fetchall()
    return [_account_from_row(row) for row in rows]


def _get_tailscale_account(
    database: sqlite3.Connection, account_id: str
) -> TailscaleAccountRecord | None:
    """Fetch one Tailscale account by ID, or None if missing."""
    row = database.execute(
        "SELECT id, label, control_url, magic_dns_suffix, split_dns_domains, "
        "is_default, status, devices_json, updated_at "
        "FROM tailscale_accounts WHERE id = ?",
        (account_id,),
    ).fetchone()
    return _account_from_row(row) if row is not None else None


def save_tailscale_account(
    database: sqlite3.Connection,
    account: TailscaleAccountInput,
    *,
    now: float,
) -> TailscaleAccountRecord:
    """Create or update a Tailscale account while enforcing a single default account."""
    label = account.label.strip()
    if not label:
        raise ValueError("Tailscale account label is required.")
    control_url = validate_control_url(account.control_url or DEFAULT_CONTROL_URL)
    magic_dns_suffix = normalize_dns_suffix(account.magic_dns_suffix)
    split_dns_domains = normalize_split_dns_domains(account.split_dns_domains)
    account_id = (account.id or "").strip() or f"ts_{uuid.uuid4().hex[:12]}"
    devices_json = _serialize_devices(account.devices)
    split_json = json.dumps(list(split_dns_domains), separators=(",", ":"))
    with transaction(database):
        existing_default = database.execute(
            "SELECT id FROM tailscale_accounts WHERE is_default = 1 LIMIT 1"
        ).fetchone()
        make_default = account.is_default or existing_default is None
        if make_default:
            database.execute("UPDATE tailscale_accounts SET is_default = 0")
        database.execute(
            "INSERT INTO tailscale_accounts ("
            "id, label, control_url, magic_dns_suffix, split_dns_domains, "
            "is_default, status, devices_json, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET "
            "label = excluded.label, "
            "control_url = excluded.control_url, "
            "magic_dns_suffix = excluded.magic_dns_suffix, "
            "split_dns_domains = excluded.split_dns_domains, "
            "is_default = CASE WHEN excluded.is_default = 1 THEN 1 ELSE is_default END, "
            "status = excluded.status, "
            "devices_json = excluded.devices_json, "
            "updated_at = excluded.updated_at",
            (
                account_id,
                label,
                control_url,
                magic_dns_suffix,
                split_json,
                1 if make_default else 0,
                account.status,
                devices_json,
                now,
            ),
        )
        saved = _get_tailscale_account(database, account_id)
    assert saved is not None
    return saved


def set_default_tailscale_account(
    database: sqlite3.Connection,
    account_id: str,
    *,
    now: float,
) -> TailscaleAccountRecord:
    """Make `account_id` the sole default Tailscale account."""
    with transaction(database):
        exists = database.execute(
            "SELECT 1 FROM tailscale_accounts WHERE id = ?", (account_id,)
        ).fetchone()
        if exists is None:
            raise KeyError(f"Tailscale account not found: {account_id}")
        database.execute("UPDATE tailscale_accounts SET is_default = 0")
        database.execute(
            "UPDATE tailscale_accounts SET is_default = 1, updated_at = ? WHERE id = ?",
            (now, account_id),
        )
        updated = _get_tailscale_account(database, account_id)
    assert updated is not None
    return updated


def remove_tailscale_account(
    database: sqlite3.Connection,
    account_id: str,
    *,
    now: float,
) -> bool:
    """Delete a Tailscale account and promote another to default if needed."""
    with transaction(database):
        row = database.execute(
            "SELECT is_default FROM tailscale_accounts WHERE id = ?", (account_id,)
        ).fetchone()
        if row is None:
            return False
        was_default = bool(row[0])
        database.execute("DELETE FROM tailscale_accounts WHERE id = ?", (account_id,))
        if was_default:
            replacement = database.execute(
                "SELECT id FROM tailscale_accounts ORDER BY updated_at DESC, id ASC LIMIT 1"
            ).fetchone()
            if replacement is not None:
                database.execute(
                    "UPDATE tailscale_accounts SET is_default = 1, updated_at = ? WHERE id = ?",
                    (now, str(replacement[0])),
                )
    return True


def _ca_from_row(row: tuple[Any, ...]) -> TrustedCaRecord:
    return TrustedCaRecord(
        id=str(row[0]),
        label=str(row[1]),
        subject_cn=str(row[2]),
        issuer_cn=str(row[3]),
        sha256_fingerprint=str(row[4]),
        not_before=str(row[5]),
        not_after=str(row[6]),
        pem=str(row[7]),
        created_at=float(row[8]),
    )


def list_trusted_ca_certs(database: sqlite3.Connection) -> list[TrustedCaRecord]:
    """List installed Trusted Private CA certificates in installation order."""
    rows = database.execute(
        "SELECT id, label, subject_cn, issuer_cn, sha256_fingerprint, "
        "not_before, not_after, pem, created_at "
        "FROM trusted_ca_certs ORDER BY created_at ASC, id ASC"
    ).fetchall()
    return [_ca_from_row(row) for row in rows]


def _sync_trusted_ca_bundle(
    database: sqlite3.Connection,
    *,
    bundle_path: Path | None = None,
) -> Path | None:
    """Sync the profile's `trusted_ca_bundle.pem` file with stored CA certificates."""
    pems = [
        str(row[0])
        for row in database.execute(
            "SELECT pem FROM trusted_ca_certs ORDER BY created_at ASC, id ASC"
        ).fetchall()
    ]
    return write_ca_bundle(bundle_path or ca_bundle_path(), pems)


def add_trusted_ca_cert(
    database: sqlite3.Connection,
    *,
    label: str,
    pem: str,
    now: float,
    bundle_path: Path | None = None,
) -> TrustedCaRecord:
    """Validate and install a Trusted Private CA certificate (enforcing MAX_TRUSTED_CA_CERTS)."""
    parsed = parse_trusted_ca_pem(pem, now=datetime.fromtimestamp(now, tz=UTC))
    cert_label = label.strip() or parsed.subject_cn
    cert_id = f"ca_{uuid.uuid4().hex[:12]}"
    with transaction(database):
        duplicate = database.execute(
            "SELECT 1 FROM trusted_ca_certs WHERE sha256_fingerprint = ?",
            (parsed.sha256_fingerprint,),
        ).fetchone()
        if duplicate is not None:
            raise ValueError("This CA certificate is already installed.")
        (count,) = database.execute("SELECT COUNT(*) FROM trusted_ca_certs").fetchone()
        if int(count) >= MAX_TRUSTED_CA_CERTS:
            raise ValueError(
                f"At most {MAX_TRUSTED_CA_CERTS} trusted CA certificates can be installed."
            )
        database.execute(
            "INSERT INTO trusted_ca_certs ("
            "id, label, subject_cn, issuer_cn, sha256_fingerprint, "
            "not_before, not_after, pem, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                cert_id,
                cert_label,
                parsed.subject_cn,
                parsed.issuer_cn,
                parsed.sha256_fingerprint,
                parsed.not_before,
                parsed.not_after,
                parsed.pem,
                now,
            ),
        )
    _sync_trusted_ca_bundle(database, bundle_path=bundle_path)
    return TrustedCaRecord(
        id=cert_id,
        label=cert_label,
        subject_cn=parsed.subject_cn,
        issuer_cn=parsed.issuer_cn,
        sha256_fingerprint=parsed.sha256_fingerprint,
        not_before=parsed.not_before,
        not_after=parsed.not_after,
        pem=parsed.pem,
        created_at=now,
    )


def remove_trusted_ca_cert(
    database: sqlite3.Connection,
    cert_id: str,
    *,
    bundle_path: Path | None = None,
) -> bool:
    """Remove an installed Trusted Private CA certificate and update the bundle file."""
    with transaction(database):
        cursor = database.execute("DELETE FROM trusted_ca_certs WHERE id = ?", (cert_id,))
        removed = cursor.rowcount > 0
    if removed:
        _sync_trusted_ca_bundle(database, bundle_path=bundle_path)
    return removed
