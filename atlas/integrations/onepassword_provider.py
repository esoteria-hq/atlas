"""Sealed pairing and desktop-extension state for native @1Password brokered logins."""

from __future__ import annotations

import asyncio
import json
import threading
import weakref
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from atlas import credential_values, paths
from atlas.integrations import tokens

type OnePasswordMode = Literal["brokered_oauth", "local_desktop_relay", "disconnected"]
type _ConnectedMode = Literal["brokered_oauth", "local_desktop_relay"]

RECONNECT_INSTRUCTIONS = "Click Connect 1Password in Settings or the card above to pair again."
_FILE_VERSION = 1

_LOCKS_GUARD = threading.Lock()
_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[Path, asyncio.Lock]] = (
    weakref.WeakKeyDictionary()
)
_DETECTIONS_GUARD = threading.Lock()
_DETECTIONS: dict[Path, tuple[bool, str | None, str | None]] = {}
_PAIRING_ERRORS: dict[Path, str] = {}


@dataclass(frozen=True, slots=True)
class ConnectDetails:
    """Optional pairing metadata attached when connecting 1Password."""

    account_label: str | None = None
    app_version: str | None = None
    pairing_token: str | None = None
    auto_fill: bool | None = None


@dataclass(frozen=True, slots=True)
class OnePasswordConnectionState:
    """Non-secret status of this profile's 1Password broker or desktop relay connection."""

    connected: bool
    mode: OnePasswordMode
    account_label: str | None = None
    app_version: str | None = None
    connected_at: float | None = None
    auto_fill: bool = False
    detected_on_device: bool = False
    detected_platform: str | None = None
    pairing_error: str | None = None
    has_pairing_token: bool = False
    updated_at: float = 0.0


def _state_path() -> Path:
    return paths.credentials_dir() / "onepassword.json"


def _state_lock(path: Path) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    resolved = path.resolve()
    with _LOCKS_GUARD:
        by_path = _LOCKS.setdefault(loop, {})
        lock = by_path.get(resolved)
        if lock is None:
            lock = asyncio.Lock()
            by_path[resolved] = lock
        return lock


def _detected_for(path: Path) -> tuple[bool, str | None, str | None]:
    with _DETECTIONS_GUARD:
        return _DETECTIONS.get(path.resolve(), (False, None, None))


def _set_detected_for(
    path: Path, *, detected: bool, platform: str | None, app_version: str | None
) -> None:
    with _DETECTIONS_GUARD:
        _DETECTIONS[path.resolve()] = (detected, platform, app_version)


def _error_for(path: Path) -> str | None:
    with _DETECTIONS_GUARD:
        return _PAIRING_ERRORS.get(path.resolve())


def _set_error_for(path: Path, error: str | None) -> None:
    with _DETECTIONS_GUARD:
        if error is None:
            _PAIRING_ERRORS.pop(path.resolve(), None)
        else:
            _PAIRING_ERRORS[path.resolve()] = error


def _with_reconnect(reason: str) -> str:
    cleaned = reason.strip()
    if not cleaned:
        return RECONNECT_INSTRUCTIONS
    if RECONNECT_INSTRUCTIONS in cleaned:
        return cleaned
    return f"{cleaned} {RECONNECT_INSTRUCTIONS}"


def _disconnected(
    path: Path,
    *,
    auto_fill: bool = False,
    pairing_error: str | None = None,
    updated_at: float = 0.0,
) -> OnePasswordConnectionState:
    detected, platform, detected_version = _detected_for(path)
    effective_error = pairing_error if pairing_error is not None else _error_for(path)
    return OnePasswordConnectionState(
        connected=False,
        mode="disconnected",
        account_label=None,
        app_version=detected_version,
        connected_at=None,
        auto_fill=auto_fill,
        detected_on_device=detected,
        detected_platform=platform,
        pairing_error=effective_error,
        has_pairing_token=False,
        updated_at=updated_at,
    )


def _optional_text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _read_raw(path: Path) -> tuple[dict[str, object] | None, str | None]:
    try:
        raw = tokens.read_private(path)
    except FileNotFoundError:
        return None, None
    except (tokens.CredentialsShut, json.JSONDecodeError, ValueError, OSError):
        return None, _with_reconnect("Your saved 1Password pairing could not be opened.")
    if not isinstance(raw, dict):
        return None, _with_reconnect("Your saved 1Password pairing data was unreadable.")
    return cast(dict[str, object], raw), None


def _state_from_raw(path: Path, raw: dict[str, object]) -> OnePasswordConnectionState:
    detected_mem, platform_mem, version_mem = _detected_for(path)
    mode_raw = raw.get("mode")
    mode: OnePasswordMode = (
        mode_raw
        if mode_raw in ("brokered_oauth", "local_desktop_relay", "disconnected")
        else "disconnected"
    )
    connected = bool(raw.get("connected", False)) and mode != "disconnected"
    connected_at = raw.get("connected_at")
    updated_at = raw.get("updated_at")
    pairing_token = _optional_text(raw.get("pairing_token"))
    if pairing_token and len(pairing_token) >= credential_values.SHORTEST_MASKED:
        credential_values.remember(pairing_token)
    return OnePasswordConnectionState(
        connected=connected,
        mode=mode if connected else "disconnected",
        account_label=_optional_text(raw.get("account_label")),
        app_version=_optional_text(raw.get("app_version")) or version_mem,
        connected_at=float(connected_at) if isinstance(connected_at, (int, float)) else None,
        auto_fill=bool(raw.get("auto_fill", False)),
        detected_on_device=bool(raw.get("detected_on_device", False)) or detected_mem,
        detected_platform=_optional_text(raw.get("detected_platform")) or platform_mem,
        pairing_error=_optional_text(raw.get("pairing_error")),
        has_pairing_token=pairing_token is not None,
        updated_at=float(updated_at) if isinstance(updated_at, (int, float)) else 0.0,
    )


def _write_raw(path: Path, state: OnePasswordConnectionState, *, pairing_token: str | None) -> None:
    if pairing_token and len(pairing_token) >= credential_values.SHORTEST_MASKED:
        credential_values.remember(pairing_token)
    payload: dict[str, object] = {
        "version": _FILE_VERSION,
        "connected": state.connected,
        "mode": state.mode,
        "account_label": state.account_label,
        "app_version": state.app_version,
        "connected_at": state.connected_at,
        "auto_fill": state.auto_fill,
        "detected_on_device": state.detected_on_device,
        "detected_platform": state.detected_platform,
        "pairing_error": state.pairing_error,
        "pairing_token": pairing_token,
        "updated_at": state.updated_at,
    }
    tokens.write_private(path, payload)


def load_state() -> OnePasswordConnectionState:
    """Load non-secret 1Password connection status from the sealed credentials file."""
    path = _state_path()
    raw, error = _read_raw(path)
    if error is not None:
        return _disconnected(path, pairing_error=error)
    if raw is None:
        return _disconnected(path)
    return _state_from_raw(path, raw)


async def connect(
    *,
    mode: _ConnectedMode,
    now: float,
    details: ConnectDetails | None = None,
) -> OnePasswordConnectionState:
    """Pair or reconnect 1Password and seal metadata under `credentials/onepassword.json`."""
    info = details or ConnectDetails()
    path = _state_path()
    async with _state_lock(path):
        raw, _ = _read_raw(path)
        current = _state_from_raw(path, raw) if raw is not None else _disconnected(path)
        detected_mem, platform_mem, version_mem = _detected_for(path)
        existing_token = _optional_text(raw.get("pairing_token")) if raw is not None else None
        next_token = _optional_text(info.pairing_token) or existing_token
        next_state = OnePasswordConnectionState(
            connected=True,
            mode=mode,
            account_label=_optional_text(info.account_label) or current.account_label,
            app_version=_optional_text(info.app_version) or current.app_version or version_mem,
            connected_at=now,
            auto_fill=current.auto_fill if info.auto_fill is None else info.auto_fill,
            detected_on_device=current.detected_on_device or detected_mem,
            detected_platform=current.detected_platform or platform_mem,
            pairing_error=None,
            has_pairing_token=next_token is not None,
            updated_at=now,
        )
        _set_error_for(path, None)
        _write_raw(path, next_state, pairing_token=next_token)
        return next_state


async def refresh_token(
    *,
    refresh: Callable[[OnePasswordConnectionState], Awaitable[str]],
    now: float,
) -> OnePasswordConnectionState:
    """Refresh the sealed pairing token behind the connection lock so races never drop keys."""
    path = _state_path()
    async with _state_lock(path):
        raw, error = _read_raw(path)
        if error is not None or raw is None:
            return _disconnected(path, pairing_error=error)
        current = _state_from_raw(path, raw)
        if not current.connected:
            return current
        new_token = _optional_text(await refresh(current))
        if new_token is None:
            failed = OnePasswordConnectionState(
                connected=current.connected,
                mode=current.mode,
                account_label=current.account_label,
                app_version=current.app_version,
                connected_at=current.connected_at,
                auto_fill=current.auto_fill,
                detected_on_device=current.detected_on_device,
                detected_platform=current.detected_platform,
                pairing_error=_with_reconnect("1Password token refresh returned no pairing key."),
                has_pairing_token=current.has_pairing_token,
                updated_at=now,
            )
            _write_raw(path, failed, pairing_token=_optional_text(raw.get("pairing_token")))
            return failed
        refreshed = OnePasswordConnectionState(
            connected=current.connected,
            mode=current.mode,
            account_label=current.account_label,
            app_version=current.app_version,
            connected_at=current.connected_at,
            auto_fill=current.auto_fill,
            detected_on_device=current.detected_on_device,
            detected_platform=current.detected_platform,
            pairing_error=None,
            has_pairing_token=True,
            updated_at=now,
        )
        _set_error_for(path, None)
        _write_raw(path, refreshed, pairing_token=new_token)
        return refreshed


async def record_pairing_error(reason: str, *, now: float) -> OnePasswordConnectionState:
    """Attach clear reconnect instructions when pairing or relay handshake fails."""
    path = _state_path()
    async with _state_lock(path):
        raw, _ = _read_raw(path)
        current = _state_from_raw(path, raw) if raw is not None else _disconnected(path)
        message = _with_reconnect(reason)
        _set_error_for(path, message)
        updated = OnePasswordConnectionState(
            connected=current.connected,
            mode=current.mode,
            account_label=current.account_label,
            app_version=current.app_version,
            connected_at=current.connected_at,
            auto_fill=current.auto_fill,
            detected_on_device=current.detected_on_device,
            detected_platform=current.detected_platform,
            pairing_error=message,
            has_pairing_token=current.has_pairing_token,
            updated_at=now,
        )
        if raw is not None or current.connected:
            token = _optional_text(raw.get("pairing_token")) if raw is not None else None
            _write_raw(path, updated, pairing_token=token)
        return updated


async def disconnect(*, now: float, error_reason: str | None = None) -> OnePasswordConnectionState:
    """Idempotently clear 1Password pairing and delete the sealed credentials file."""
    path = _state_path()
    async with _state_lock(path):
        raw, read_error = _read_raw(path)
        prior_error = (
            _optional_text(raw.get("pairing_error")) if raw is not None else read_error
        ) or _error_for(path)
        _set_error_for(path, None)
        path.unlink(missing_ok=True)
        reason = _optional_text(error_reason) or prior_error
        return _disconnected(
            path,
            auto_fill=False,
            pairing_error=_with_reconnect(reason) if reason is not None else None,
            updated_at=now,
        )


async def set_preference(*, auto_fill: bool, now: float) -> OnePasswordConnectionState:
    """Persist the user's explicit 1Password auto-fill preference inside the sealed file."""
    path = _state_path()
    async with _state_lock(path):
        raw, error = _read_raw(path)
        if error is not None:
            return _disconnected(path, auto_fill=auto_fill, pairing_error=error, updated_at=now)
        current = _state_from_raw(path, raw) if raw is not None else _disconnected(path)
        updated = OnePasswordConnectionState(
            connected=current.connected,
            mode=current.mode,
            account_label=current.account_label,
            app_version=current.app_version,
            connected_at=current.connected_at,
            auto_fill=auto_fill,
            detected_on_device=current.detected_on_device,
            detected_platform=current.detected_platform,
            pairing_error=current.pairing_error,
            has_pairing_token=current.has_pairing_token,
            updated_at=now,
        )
        token = _optional_text(raw.get("pairing_token")) if raw is not None else None
        _write_raw(path, updated, pairing_token=token)
        return updated


async def record_device_detection(
    *,
    detected: bool,
    platform: str | None,
    app_version: str | None = None,
    now: float = 0.0,
) -> OnePasswordConnectionState:
    """Record desktop relay/device detection and update sealed metadata when connected."""
    path = _state_path()
    async with _state_lock(path):
        clean_platform = _optional_text(platform)
        clean_version = _optional_text(app_version)
        _set_detected_for(
            path, detected=detected, platform=clean_platform, app_version=clean_version
        )
        raw, error = _read_raw(path)
        if error is not None:
            return _disconnected(path, pairing_error=error, updated_at=now)
        if raw is None:
            return _disconnected(path, updated_at=now)
        current = _state_from_raw(path, raw)
        updated = OnePasswordConnectionState(
            connected=current.connected,
            mode=current.mode,
            account_label=current.account_label,
            app_version=clean_version or current.app_version,
            connected_at=current.connected_at,
            auto_fill=current.auto_fill,
            detected_on_device=detected,
            detected_platform=clean_platform,
            pairing_error=current.pairing_error,
            has_pairing_token=current.has_pairing_token,
            updated_at=now or current.updated_at,
        )
        _write_raw(path, updated, pairing_token=_optional_text(raw.get("pairing_token")))
        return updated
