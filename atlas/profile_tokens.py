"""Profile token storage: primary token hash (`token.sha256`) and per-device token hashes
(`tokens.json`). Plaintext tokens are never written to disk."""

import base64
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import cast
from urllib.parse import urlsplit

from atlas import file_locks, paths


@dataclass(frozen=True)
class DeviceToken:
    id: str
    name: str
    sha256: str
    created_at: str = ""


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _write_private_text(path: paths.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(text)
    os.replace(staged, path)


def save_token(token: str) -> None:
    """Make `token` the profile's primary token, replacing any other. Only its hash is written."""
    paths.atlas_home().mkdir(parents=True, exist_ok=True)
    with file_locks.held(paths.token_lock()):
        _write_private_text(paths.token_hash(), _digest(token) + "\n")
        paths.pairing_ticket().unlink(missing_ok=True)


def forget_token() -> None:
    """Remove the profile's primary token hash."""
    with file_locks.held(paths.token_lock()):
        paths.token_hash().unlink(missing_ok=True)
        paths.pairing_ticket().unlink(missing_ok=True)


def primary_token_hash() -> str:
    try:
        return paths.token_hash().read_text(encoding="utf-8").strip().lower()
    except OSError:
        return ""


def list_device_tokens() -> list[DeviceToken]:
    """All active per-device token records from `tokens.json`."""
    try:
        raw: object = json.loads(paths.device_tokens().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    out: list[DeviceToken] = []
    for item in cast(list[object], raw):
        if not isinstance(item, dict):
            continue
        fields = cast(dict[str, object], item)
        tid = fields.get("id")
        name = fields.get("name")
        sha = fields.get("sha256")
        created_at = fields.get("created_at")
        if isinstance(tid, str) and tid and isinstance(name, str) and isinstance(sha, str) and sha:
            out.append(
                DeviceToken(
                    id=tid,
                    name=name,
                    sha256=sha.lower(),
                    created_at=created_at if isinstance(created_at, str) else "",
                )
            )
    return out


def _save_device_tokens(records: list[DeviceToken]) -> None:
    payload = [
        {
            "id": record.id,
            "name": record.name,
            "sha256": record.sha256,
            "created_at": record.created_at,
        }
        for record in records
    ]
    _write_private_text(paths.device_tokens(), json.dumps(payload, indent=2) + "\n")


def create_device_token(name: str = "device", *, created_at: str = "") -> tuple[DeviceToken, str]:
    """Create a fresh per-device token, storing only its SHA-256 hash in `tokens.json`."""
    paths.atlas_home().mkdir(parents=True, exist_ok=True)
    with file_locks.held(paths.token_lock()):
        return _create_device_token(name, created_at)


def _create_device_token(name: str, created_at: str) -> tuple[DeviceToken, str]:
    label = name.strip() or "device"
    raw_token = secrets.token_urlsafe(32)
    record = DeviceToken(
        id=secrets.token_hex(6),
        name=label,
        sha256=_digest(raw_token),
        created_at=created_at,
    )
    records = list_device_tokens()
    records.append(record)
    _save_device_tokens(records)
    return record, raw_token


def revoke_device_token(token_id_or_digest: str) -> DeviceToken | None:
    """Remove a per-device token matching `id` or `sha256` digest; return it if found."""
    target = token_id_or_digest.strip().lower()
    if not target or not target.isascii() or not paths.device_tokens().exists():
        return None
    with file_locks.held(paths.token_lock()):
        records = list_device_tokens()
        kept: list[DeviceToken] = []
        removed: DeviceToken | None = None
        for record in records:
            if removed is None and (
                hmac.compare_digest(record.id.lower(), target)
                or hmac.compare_digest(record.sha256, target)
            ):
                removed = record
            else:
                kept.append(record)
        if removed is not None:
            _save_device_tokens(kept)
        return removed


def find_device_token_by_digest(digest: str) -> DeviceToken | None:
    target = digest.lower()
    for record in list_device_tokens():
        if hmac.compare_digest(record.sha256, target):
            return record
    return None


def all_token_hashes() -> list[str]:
    hashes: list[str] = []
    if primary := primary_token_hash():
        hashes.append(primary)
    hashes.extend(record.sha256 for record in list_device_tokens())
    return hashes


PAIRING_SECONDS = 300


def pairing_code(server_url: str, now: datetime, *, issuer: str) -> str:
    """Replace the profile's one pending ticket. The phone must reach this same engine."""
    address = server_url.rstrip("/")
    parts = urlsplit(address)
    if (
        not parts.hostname
        or parts.username is not None
        or parts.port == 0
        or "?" in address
        or "#" in address
        or any(c.isspace() or not c.isprintable() or c in "'\"\\" for c in address)
        or not (
            parts.scheme == "https"
            or (parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1", "::1"})
        )
    ):
        raise ValueError("Use the HTTPS address of your Atlas.")
    ticket = secrets.token_urlsafe(32)
    with file_locks.held(paths.token_lock()):
        if not issuer or not hmac.compare_digest(issuer, primary_token_hash()):
            raise PermissionError("Only the profile owner can issue a connect code.")
        deadline = now.timestamp() + PAIRING_SECONDS
        _write_private_text(paths.pairing_ticket(), f"{deadline} {_digest(ticket)}\n")
    body = json.dumps({"server_url": address, "ticket": ticket}, separators=(",", ":"))
    return "atlas_pair1_" + base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")


def exchange_ticket(ticket: str, name: str, now: datetime) -> tuple[DeviceToken, str] | None:
    """Consume before creating a key so a crash cannot leave a redeemable ticket behind."""
    with file_locks.held(paths.token_lock()):
        try:
            expiry, expected = paths.pairing_ticket().read_text(encoding="ascii").split()
            remaining = float(expiry) - now.timestamp()
        except (OSError, ValueError):
            return None
        if not (0 < remaining <= PAIRING_SECONDS) or not primary_token_hash():
            return None
        if not hmac.compare_digest(expected, _digest(ticket)):
            return None
        paths.pairing_ticket().unlink()
        return _create_device_token(name, now.isoformat())
