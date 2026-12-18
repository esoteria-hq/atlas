"""In-memory 10-minute brokered credential leases wrapped in PrivateValue."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from atlas import credential_values
from atlas.integrations.cloud_computer_private_fill import PrivateValue
from atlas.web_origins import web_origin

LEASE_TTL_SECONDS = 600.0
_EXPIRED_HISTORY_LIMIT = 512

type LoginPart = Literal["username", "password", "totp"]
type _LeaseKey = tuple[str, str]


class LeaseMissing(KeyError):
    """No active brokered lease matches that request ID and origin."""


class LeaseExpired(TimeoutError):
    """The brokered 10-minute lease for that request ID and origin has expired."""


@dataclass(frozen=True, slots=True)
class SecretParts:
    """Approved transient credential strings wrapped into `PrivateValue` inside a lease."""

    username: str | None = None
    password: str | None = None
    totp: str | None = None


@dataclass(frozen=True, slots=True)
class BrokeredLoginLease:
    """Transient origin-bound credential lease held strictly in memory until `expires_at`."""

    request_id: str
    session_id: str
    origin: str
    expires_at: float
    parts: dict[LoginPart, PrivateValue]

    def __repr__(self) -> str:
        part_names = tuple(self.parts)
        return (
            f"BrokeredLoginLease(request_id={self.request_id!r}, session_id={self.session_id!r}, "
            f"origin={self.origin!r}, expires_at={self.expires_at!r}, parts={part_names!r})"
        )


_leases: dict[_LeaseKey, BrokeredLoginLease] = {}
_timers: dict[_LeaseKey, asyncio.TimerHandle] = {}
_expired: OrderedDict[_LeaseKey, float] = OrderedDict()


def normalize_origin(origin: str) -> str:
    """Normalize an origin via `web_origin`, falling back cleanly on non-URL test strings."""
    cleaned = origin.strip()
    canonical = web_origin(cleaned)
    if canonical:
        return canonical
    return cleaned.rstrip("/").lower()


def _record_expired(key: _LeaseKey, expired_at: float) -> None:
    _expired[key] = expired_at
    _expired.move_to_end(key)
    while len(_expired) > _EXPIRED_HISTORY_LIMIT:
        _expired.popitem(last=False)


def _drop_key(key: _LeaseKey, *, mark_expired_at: float | None = None) -> None:
    handle = _timers.pop(key, None)
    if handle is not None:
        handle.cancel()
    _leases.pop(key, None)
    if mark_expired_at is not None:
        _record_expired(key, mark_expired_at)
    else:
        _expired.pop(key, None)


def _schedule_cleanup(key: _LeaseKey, expires_at: float) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    # real clock: drops expired leases from memory; reads check injected `now`
    handle = loop.call_later(LEASE_TTL_SECONDS, _drop_key_expired, key, expires_at)
    _timers[key] = handle


def _drop_key_expired(key: _LeaseKey, expires_at: float) -> None:
    existing = _leases.get(key)
    if existing is not None and existing.expires_at == expires_at:
        _drop_key(key, mark_expired_at=expires_at)


def grant(
    *,
    request_id: str,
    session_id: str,
    origin: str,
    now: float,
    secrets: SecretParts,
) -> BrokeredLoginLease:
    """Grant a 10-minute in-memory `PrivateValue` lease for one approved origin."""
    normalized = normalize_origin(origin)
    key = (request_id, normalized)
    _drop_key(key)

    parts: dict[LoginPart, PrivateValue] = {}
    if secrets.username is not None and secrets.username != "":
        parts["username"] = PrivateValue(secrets.username)
    if secrets.password is not None and secrets.password != "":
        parts["password"] = PrivateValue(secrets.password)
        credential_values.remember(secrets.password)
    if secrets.totp is not None and secrets.totp != "":
        parts["totp"] = PrivateValue(secrets.totp)
        credential_values.remember(secrets.totp)

    expires_at = now + LEASE_TTL_SECONDS
    lease = BrokeredLoginLease(
        request_id=request_id,
        session_id=session_id,
        origin=normalized,
        expires_at=expires_at,
        parts=parts,
    )
    _leases[key] = lease
    _schedule_cleanup(key, expires_at)
    return lease


def read_valid(request_id: str, origin: str, now: float) -> BrokeredLoginLease:
    """Return an active lease matching `(request_id, origin)` or raise Missing/Expired."""
    normalized = normalize_origin(origin)
    key = (request_id, normalized)
    lease = _leases.get(key)
    if lease is None:
        if key in _expired:
            raise LeaseExpired(f"Lease for {normalized} expired.")
        raise LeaseMissing(f"No lease for request {request_id!r} and origin {normalized!r}.")
    if lease.expires_at <= now:
        _drop_key(key, mark_expired_at=lease.expires_at)
        raise LeaseExpired(f"Lease for {normalized} expired.")
    return lease


def find_covering_lease(
    session_id: str, origin: str, required_parts: Sequence[LoginPart], now: float
) -> BrokeredLoginLease | None:
    """Return an active lease in `session_id` whose origin and parts cover the request."""
    normalized = normalize_origin(origin)
    needed = set(required_parts)
    for key, lease in list(_leases.items()):
        if lease.expires_at <= now:
            _drop_key(key, mark_expired_at=lease.expires_at)
            continue
        if (
            lease.session_id == session_id
            and lease.origin == normalized
            and needed.issubset(lease.parts)
        ):
            return lease
    return None


def covers_origins(
    session_id: str,
    requested: Sequence[tuple[str, Sequence[LoginPart]]],
    now: float,
) -> bool:
    """True when active leases in `session_id` already cover every requested origin and part."""
    return all(
        find_covering_lease(session_id, origin, parts, now) is not None
        for origin, parts in requested
    )


def revoke_request(request_id: str) -> None:
    """Evict all leases and timers for `request_id` immediately."""
    for key in [candidate for candidate in _leases if candidate[0] == request_id]:
        _drop_key(key)
    for key in [candidate for candidate in _expired if candidate[0] == request_id]:
        _expired.pop(key, None)


def revoke_session(session_id: str) -> None:
    """Evict all leases and timers held for `session_id` immediately."""
    for key, lease in list(_leases.items()):
        if lease.session_id == session_id:
            _drop_key(key)


def revoke_all() -> None:
    """Clear every held lease, timer, and expiry record from memory."""
    for key in list(_leases):
        _drop_key(key)
    for handle in _timers.values():
        handle.cancel()
    _timers.clear()
    _expired.clear()


def active_count(now: float) -> int:
    """Prune expired leases as of `now` and return the count of currently active leases."""
    for key, lease in list(_leases.items()):
        if lease.expires_at <= now:
            _drop_key(key, mark_expired_at=lease.expires_at)
    return len(_leases)
