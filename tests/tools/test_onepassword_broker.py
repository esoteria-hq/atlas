"""Tests for @1Password brokered tools (`GetOnePasswordStatus`, `RequestOnePasswordLogins`,
`FillOnePasswordLogin`) and toolset/discovery placement."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.approvals import onepassword_leases
from atlas.approvals.onepassword_leases import SecretParts
from atlas.integrations import onepassword_provider
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_private_fill import (
    FieldReceipt,
    PrivateFieldFill,
    PrivateFillReceipt,
)
from atlas.integrations.onepassword_provider import ConnectDetails
from atlas.memory.store import MemoryStore
from atlas.store import onepassword_broker as store
from atlas.store import tasks
from atlas.store.db import connect
from atlas.tools import discovery, onepassword_broker, toolsets
from atlas.tools.registry import FinishedCall, namespace_of, registered_names
from atlas.tools.tool_context import RunContext, ServiceContext, ToolContext
from tests.api.cloud_computers import name_cloud_computer
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer

pytestmark = pytest.mark.anyio


@pytest.fixture
def env_setup() -> Iterator[tuple[sqlite3.Connection, FakeCloudComputer, str, str]]:
    with closing(connect()) as db:
        from atlas.store.sessions import Message, add_message, create_session

        create_session(db, "sess-op", source="chat", model="gpt-6-luna", now=1_000.0)
        msg_id = add_message(db, "sess-op", Message("user", "Sign in with @1Password"), now=1_000.0)
        task = begin_task(db, msg_id)
        fake = FakeCloudComputer()
        yield db, fake, task.session_id, task.id


def begin_task(db: sqlite3.Connection, message_id: int) -> tasks.Task:
    return tasks.begin(
        db,
        session_id="sess-op",
        message_id=message_id,
        instruction="Sign in",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=1_000.0,
    )


def _context(
    db: sqlite3.Connection,
    fake: FakeCloudComputer,
    *,
    session_id: str,
    task_id: str | None = None,
    call_id: str = "call-1",
    trigger: str = "chat",
    now: float = 1_000.0,
) -> ToolContext:
    name_cloud_computer()
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    task = tasks.find(db, task_id) if task_id else None
    if task is not None and task.status == "running" and task.lease_until <= now:
        task = tasks.claim(db, task.id, "eng-1", now=now) or task
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=db,
        clock=lambda: datetime.fromtimestamp(now, UTC),
        services=ServiceContext(cloud_computer=client),
        run_state=RunContext(trigger=trigger, tool_call_id=call_id, task=task),
    )


def _approved_request(
    db: sqlite3.Connection,
    *,
    session_id: str,
    task_id: str,
    request_id: str,
    origin: str,
    parts: tuple[store.LoginPart, ...],
    now: float,
    secrets: SecretParts,
) -> store.OnePasswordLoginRequest:
    created = store.create_request(
        db,
        spec=store.NewLoginRequest(
            request_id=request_id,
            session_id=session_id,
            task_id=task_id,
            tool_call_id=f"call-{request_id}",
            goal="Sign in",
            reason="Approve origin",
            logins=[
                store.RequestedLoginSpec(site="Site", origin=origin, label="Work", parts=parts)
            ],
            expires_at=now + 600.0,
        ),
        now=now,
    )
    store.approve_request(db, created.id, now=now + 5.0)
    onepassword_leases.grant(
        request_id=created.id,
        session_id=session_id,
        origin=origin,
        now=now + 5.0,
        secrets=secrets,
    )
    return created


def test_tools_registered_in_cloud_computer_namespace_and_user_sign_ins() -> None:
    for name in ("GetOnePasswordStatus", "RequestOnePasswordLogins", "FillOnePasswordLogin"):
        assert name in registered_names()
        assert namespace_of(name) == "cloud-computer"
        assert name in toolsets.tools_in("chat")
        assert name not in toolsets.tools_in("routine")
        assert name not in discovery.CHAT_ALWAYS_SENT


async def test_request_returns_fallback_when_disconnected_and_get_status_works(
    env_setup: tuple[sqlite3.Connection, FakeCloudComputer, str, str],
) -> None:
    db, fake, session_id, task_id = env_setup
    await onepassword_provider.record_device_detection(
        detected=True, platform="darwin", app_version="8.10.22", now=1_000.0
    )
    ctx = _context(db, fake, session_id=session_id, task_id=task_id)

    status_out = json.loads(await onepassword_broker.get_onepassword_status({}, ctx))
    assert status_out["connected"] is False
    assert status_out["detected_on_device"] is True

    req_out = json.loads(
        await onepassword_broker.request_onepassword_logins(
            {
                "goal": "Check Linear inbox",
                "reason": "Need Linear session to inspect open tickets",
                "logins": [
                    {
                        "site": "Linear",
                        "origin": "https://app.linear.app",
                        "label": "Linear Work",
                        "parts": ["username", "password"],
                    }
                ],
            },
            ctx,
        )
    )
    assert req_out["status"] == "not_connected"
    assert req_out["connect_available"] is True
    assert req_out["fallback"] == "RequestUserForm"


async def test_request_enforces_limits_and_refuses_non_user_chat(
    env_setup: tuple[sqlite3.Connection, FakeCloudComputer, str, str],
) -> None:
    db, fake, session_id, task_id = env_setup
    await onepassword_provider.connect(
        mode="local_desktop_relay",
        now=1_000.0,
        details=ConnectDetails(account_label="Work", pairing_token="tok-tools-111"),
    )

    too_many = await onepassword_broker.request_onepassword_logins(
        {
            "goal": "Goal",
            "reason": "Reason",
            "logins": [
                {
                    "site": f"Site{i}",
                    "origin": f"https://s{i}.example.com",
                    "label": f"L{i}",
                    "parts": ["password"],
                }
                for i in range(6)
            ],
        },
        _context(db, fake, session_id=session_id, task_id=task_id),
    )
    assert "error" in json.loads(too_many)

    routine_out = await onepassword_broker.request_onepassword_logins(
        {
            "goal": "Goal",
            "reason": "Reason",
            "logins": [
                {
                    "site": "GitHub",
                    "origin": "https://github.com",
                    "label": "GH",
                    "parts": ["username", "password"],
                }
            ],
        },
        _context(db, fake, session_id=session_id, task_id=None, trigger="routine"),
    )
    assert "error" in json.loads(routine_out)


async def test_request_creates_pending_card_and_reuses_active_lease(
    env_setup: tuple[sqlite3.Connection, FakeCloudComputer, str, str],
) -> None:
    db, fake, session_id, task_id = env_setup
    await onepassword_provider.connect(
        mode="local_desktop_relay",
        now=1_000.0,
        details=ConnectDetails(account_label="Work", pairing_token="tok-tools-111"),
    )

    pending_raw = await onepassword_broker.request_onepassword_logins(
        {
            "goal": "Review PRs",
            "reason": "Sign in to GitHub",
            "logins": [
                {
                    "site": "GitHub",
                    "origin": "https://github.com",
                    "label": "GitHub Work",
                    "parts": ["username", "password", "totp"],
                }
            ],
        },
        _context(db, fake, session_id=session_id, task_id=task_id, call_id="call-gh"),
    )
    pending_out = json.loads(pending_raw)
    assert pending_out["status"] == "pending"
    assert pending_out["expires_at"] == 1_600.0
    assert (
        onepassword_broker._request_ends_run(  # pyright: ignore[reportPrivateUsage] - checks predicate directly
            FinishedCall({}, pending_out, True)
        )
        is True
    )
    saved = store.of_call(db, session_id, "call-gh")
    assert saved is not None and saved.status == "pending"

    onepassword_leases.grant(
        request_id=saved.id,
        session_id=session_id,
        origin="https://github.com",
        now=1_010.0,
        secrets=SecretParts(
            username="octo@example.com", password="gh-password-secret", totp="654321"
        ),
    )
    store.approve_request(db, saved.id, now=1_010.0)
    reused_raw = await onepassword_broker.request_onepassword_logins(
        {
            "goal": "Review PRs",
            "reason": "Still on GitHub",
            "logins": [
                {
                    "site": "GitHub",
                    "origin": "https://github.com",
                    "label": "GitHub Work",
                    "parts": ["username", "password"],
                }
            ],
        },
        _context(
            db, fake, session_id=session_id, task_id=task_id, call_id="call-gh-2", now=1_100.0
        ),
    )
    reused = json.loads(reused_raw)
    assert reused["status"] == "approved"
    assert reused["request_id"] == saved.id
    assert (
        onepassword_broker._request_ends_run(  # pyright: ignore[reportPrivateUsage] - checks predicate directly
            FinishedCall({}, reused, True)
        )
        is False
    )


async def test_fill_uses_private_fill_supports_totp_masks_secrets_and_handles_expiry(
    env_setup: tuple[sqlite3.Connection, FakeCloudComputer, str, str],
) -> None:
    db, fake, session_id, task_id = env_setup
    secret_pwd = "stripe-ultra-secret-pwd"
    secret_totp = "789012"
    parts = ("username", "password", "totp")
    secrets = SecretParts(username="ada@stripe.com", password=secret_pwd, totp=secret_totp)
    created = _approved_request(
        db,
        session_id=session_id,
        task_id=task_id,
        request_id="req-fill",
        origin="https://dashboard.stripe.com",
        parts=parts,
        now=1_000.0,
        secrets=secrets,
    )

    expired_out = json.loads(
        await onepassword_broker.fill_onepassword_login(
            {
                "request_id": created.id,
                "origin": "https://dashboard.stripe.com",
                "username_field": {"label": "Email"},
                "password_field": {"label": "Password"},
                "totp_field": {"label": "Code"},
            },
            _context(db, fake, session_id=session_id, task_id=task_id, now=1_606.0),
        )
    )
    assert expired_out["status"] == "expired"
    assert expired_out["error_code"] == "approval_expired"
    expired_row = store.find_request(db, created.id)
    assert expired_row is not None and expired_row.status == "expired"

    created2 = _approved_request(
        db,
        session_id=session_id,
        task_id=task_id,
        request_id="req-fill-2",
        origin="https://dashboard.stripe.com",
        parts=parts,
        now=2_000.0,
        secrets=secrets,
    )
    raw_fill = await onepassword_broker.fill_onepassword_login(
        {
            "request_id": created2.id,
            "origin": "https://dashboard.stripe.com",
            "username_field": {"label": "Email"},
            "password_field": {"label": "Password"},
            "totp_field": {"selector": "input.otp"},
        },
        _context(db, fake, session_id=session_id, task_id=task_id, now=2_020.0),
    )
    assert secret_pwd not in raw_fill
    assert secret_totp not in raw_fill
    assert "ada@stripe.com" not in raw_fill
    filled_out = json.loads(raw_fill)
    assert filled_out["status"] == "filled"
    assert [f["kind"] for f in fake.requests[-1].body["fields"]] == ["username", "password", "otp"]
    filled_row = store.find_request(db, created2.id)
    assert filled_row is not None and filled_row.status == "filled"


async def test_fill_retries_once_on_sleeping_extension_then_succeeds(
    env_setup: tuple[sqlite3.Connection, FakeCloudComputer, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db, fake, session_id, task_id = env_setup
    created = _approved_request(
        db,
        session_id=session_id,
        task_id=task_id,
        request_id="req-sleep",
        origin="https://app.linear.app",
        parts=("username", "password"),
        now=1_000.0,
        secrets=SecretParts(username="ada@linear.app", password="linear-secret-password"),
    )
    attempts = 0

    async def fail_once(
        _computer: CloudComputer,
        _asker: Asker,
        _fields: list[PrivateFieldFill],
        *,
        origin: str,
        submit_after_fill: bool,
    ) -> PrivateFillReceipt:
        nonlocal attempts
        del origin, submit_after_fill
        attempts += 1
        if attempts == 1:
            raise CloudComputerError("1Password browser extension is sleeping.")
        return PrivateFillReceipt(
            fields=(
                FieldReceipt(id="username", status="filled"),
                FieldReceipt(id="password", status="filled"),
            ),
            submitted=False,
        )

    monkeypatch.setattr(onepassword_broker, "_send_private_fill", fail_once)
    ok_out = json.loads(
        await onepassword_broker.fill_onepassword_login(
            {
                "request_id": created.id,
                "origin": "https://app.linear.app",
                "username_field": {"label": "Email"},
                "password_field": {"label": "Password"},
            },
            _context(db, fake, session_id=session_id, task_id=task_id, now=1_010.0),
        )
    )
    assert attempts == 2
    assert ok_out["status"] == "filled"


async def test_fill_marks_failed_extension_sleeping_after_retry_exhausted(
    env_setup: tuple[sqlite3.Connection, FakeCloudComputer, str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db, fake, session_id, task_id = env_setup
    created = _approved_request(
        db,
        session_id=session_id,
        task_id=task_id,
        request_id="req-sleep-2",
        origin="https://app.linear.app",
        parts=("username", "password"),
        now=2_000.0,
        secrets=SecretParts(username="ada@linear.app", password="linear-secret-password"),
    )
    fail_count = 0

    async def always_sleeping(
        _computer: CloudComputer,
        _asker: Asker,
        _fields: list[PrivateFieldFill],
        *,
        origin: str,
        submit_after_fill: bool,
    ) -> PrivateFillReceipt:
        nonlocal fail_count
        del origin, submit_after_fill
        fail_count += 1
        raise CloudComputerError("1Password desktop extension is sleeping.")

    monkeypatch.setattr(onepassword_broker, "_send_private_fill", always_sleeping)
    failed_out = json.loads(
        await onepassword_broker.fill_onepassword_login(
            {
                "request_id": created.id,
                "origin": "https://app.linear.app",
                "username_field": {"label": "Email"},
                "password_field": {"label": "Password"},
            },
            _context(db, fake, session_id=session_id, task_id=task_id, now=2_010.0),
        )
    )
    assert fail_count == 2
    assert failed_out["status"] == "failed"
    assert failed_out["error_code"] == "extension_sleeping"
    failed_row = store.find_request(db, created.id)
    assert failed_row is not None
    assert failed_row.status == "failed"
    assert failed_row.error_code == "extension_sleeping"
