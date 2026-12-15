"""Tests for the in-memory 10-minute 1Password brokered lease store."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import pytest

from atlas import credential_values
from atlas.approvals import onepassword_leases as leases
from atlas.approvals.onepassword_leases import SecretParts
from atlas.integrations.cloud_computer_private_fill import PrivateValue


def test_grant_masks_repr_registers_secrets_and_expires_at_600s() -> None:
    assert leases.LEASE_TTL_SECONDS == 600.0
    lease = leases.grant(
        request_id="req-1",
        session_id="sess-1",
        origin="https://app.linear.app",
        now=1_000.0,
        secrets=SecretParts(
            username="ada@example.com",
            password="super-secret-password-99",
            totp="12345678",
        ),
    )
    assert isinstance(lease.parts["password"], PrivateValue)
    assert isinstance(lease.parts["totp"], PrivateValue)
    assert isinstance(lease.parts["username"], PrivateValue)

    rendered = repr(lease)
    assert "super-secret-password-99" not in rendered
    assert "12345678" not in rendered
    assert "ada@example.com" not in rendered

    redacted = credential_values.redact_values("pwd=super-secret-password-99 otp=12345678")
    assert "super-secret-password-99" not in redacted
    assert "12345678" not in redacted
    assert leases.active_count(1_000.0) == 1

    valid = leases.read_valid("req-1", "https://app.linear.app", 1_599.9)
    assert valid.parts["password"]._value == "super-secret-password-99"  # pyright: ignore[reportPrivateUsage] - verifies the PrivateValue wraps the raw password cleanly

    with pytest.raises(leases.LeaseMissing):
        leases.read_valid("req-1", "https://evil.linear.app", 1_100.0)
    with pytest.raises(leases.LeaseMissing):
        leases.read_valid("req-unknown", "https://app.linear.app", 1_100.0)

    with pytest.raises(leases.LeaseExpired):
        leases.read_valid("req-1", "https://app.linear.app", 1_600.0)
    assert leases.active_count(1_600.0) == 0


def test_covers_origins_and_revocations() -> None:
    leases.grant(
        request_id="req-a",
        session_id="sess-a",
        origin="https://github.com/login",
        now=2_000.0,
        secrets=SecretParts(username="octo", password="gh-password-1234"),
    )
    leases.grant(
        request_id="req-b",
        session_id="sess-b",
        origin="https://gitlab.com",
        now=2_000.0,
        secrets=SecretParts(username="fox", password="gl-password-5678"),
    )
    assert leases.active_count(2_050.0) == 2
    assert leases.covers_origins(
        "sess-a", [("https://github.com", ["username", "password"])], 2_050.0
    )
    assert not leases.covers_origins(
        "sess-a", [("https://github.com", ["username", "password", "totp"])], 2_050.0
    )
    assert not leases.covers_origins("sess-a", [("https://gitlab.com", ["password"])], 2_050.0)

    leases.revoke_request("req-a")
    assert leases.active_count(2_050.0) == 1
    with pytest.raises(leases.LeaseMissing):
        leases.read_valid("req-a", "https://github.com", 2_050.0)

    leases.revoke_session("sess-b")
    assert leases.active_count(2_050.0) == 0

    leases.grant(
        request_id="req-c",
        session_id="sess-c",
        origin="https://stripe.com",
        now=2_100.0,
        secrets=SecretParts(password="stripe-password-0000"),
    )
    assert leases.active_count(2_100.0) == 1
    leases.revoke_all()
    assert leases.active_count(2_100.0) == 0


@pytest.mark.anyio
async def test_grant_schedules_loop_timer_and_revoke_cancels_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scheduled: list[tuple[float, Callable[..., object]]] = []
    cancelled: list[bool] = []
    loop = asyncio.get_running_loop()
    real_call_later = loop.call_later

    class _HandleSpy:
        def __init__(self, inner: asyncio.TimerHandle) -> None:
            self._inner = inner

        def cancel(self) -> None:
            cancelled.append(True)
            self._inner.cancel()

    def spy_call_later(
        delay: float, callback: Callable[..., object], *args: object
    ) -> asyncio.TimerHandle:
        handle = real_call_later(delay, callback, *args)
        scheduled.append((delay, callback))
        return _HandleSpy(handle)  # pyright: ignore[reportReturnType] - spy wraps TimerHandle

    monkeypatch.setattr(loop, "call_later", spy_call_later)
    leases.grant(
        request_id="req-timer",
        session_id="sess-timer",
        origin="https://example.com",
        now=3_000.0,
        secrets=SecretParts(password="timer-secret-password"),
    )
    assert len(scheduled) == 1
    assert scheduled[0][0] == leases.LEASE_TTL_SECONDS
    leases.revoke_request("req-timer")
    assert len(cancelled) == 1
