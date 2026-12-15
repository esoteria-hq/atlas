"""WebSocket integration tests for zero-shared-vault @1Password RPCs, events, tools,
`@1Password` turn hints, waiting-card resumption, sleeping-extension retry, and cleanup."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import pytest

from atlas import paths
from atlas.approvals import onepassword_leases
from atlas.approvals.onepassword_leases import SecretParts
from atlas.harness.onepassword_hint import mentions_onepassword
from atlas.integrations import onepassword_provider
from atlas.store import onepassword_broker as store
from atlas.store import tasks
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation


def _request_tool_call(
    *,
    call_id: str,
    goal: str,
    reason: str,
    site: str,
    origin: str,
    label: str,
    parts: list[str],
) -> ToolCall:
    return ToolCall(
        "CallDynamicTool",
        {
            "namespace": "cloud-computer",
            "toolName": "RequestOnePasswordLogins",
            "arguments": {
                "goal": goal,
                "reason": reason,
                "logins": [{"site": site, "origin": origin, "label": label, "parts": parts}],
            },
        },
        call_id=call_id,
    )


def _request_cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["request"] for e in events if e["type"] == "onepassword.login_request"]


def test_status_connect_preferences_device_detection_and_offline_disconnect(
    rpc: Rpc, fake_cloud_computer: FakeCloudComputer, isolated_home: Path
) -> None:
    del isolated_home
    initial = rpc.call("onepassword.status")
    assert initial["connected"] is False
    assert initial["mode"] == "disconnected"
    assert initial["active_leases"] == 0

    detected = rpc.call(
        "onepassword.device_detected",
        {"detected": True, "platform": "darwin", "app_version": "8.12.0"},
    )
    assert detected["detected_on_device"] is True
    assert detected["detected_platform"] == "darwin"
    assert detected["app_version"] == "8.12.0"

    pairing_secret = "op-pairing-token-987654321"
    connected = rpc.call(
        "onepassword.connect",
        {
            "mode": "local_desktop_relay",
            "account_label": "Acme Engineering",
            "pairing_token": pairing_secret,
            "auto_fill": True,
        },
    )
    assert connected["connected"] is True
    assert connected["mode"] == "local_desktop_relay"
    assert connected["account_label"] == "Acme Engineering"
    assert connected["auto_fill"] is True
    assert pairing_secret not in repr(connected)

    sealed = (paths.credentials_dir() / "onepassword.json").read_text()
    assert pairing_secret not in sealed

    updated = rpc.call("onepassword.set_preference", {"auto_fill": False})
    assert updated["auto_fill"] is False

    status_events = [e for e in rpc.received() if e["type"] == "onepassword.status"]
    assert len(status_events) >= 3
    assert pairing_secret not in repr(status_events)

    # Disconnect succeeds cleanly (never 503) even when cloud computer is unavailable.
    fake_cloud_computer.down = True
    disconnected = rpc.call("onepassword.disconnect")
    assert disconnected["connected"] is False
    assert disconnected["mode"] == "disconnected"
    assert not (paths.credentials_dir() / "onepassword.json").exists()

    asyncio.run(onepassword_provider.record_pairing_error("Relay handshake timed out.", now=100.0))
    err_disc = rpc.call("onepassword.disconnect")
    assert err_disc["connected"] is False
    assert err_disc["pairing_error"] is not None
    assert "Connect 1Password" in err_disc["pairing_error"]

    again = rpc.call("onepassword.disconnect")
    assert again["connected"] is False
    assert again["mode"] == "disconnected"


def test_onepassword_mention_detection_and_turn_hint_injection(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert mentions_onepassword("Sign in using @1Password") is True
    assert mentions_onepassword("Please check @1password now") is True
    assert mentions_onepassword("email alice@1password.com") is False
    assert mentions_onepassword("hello world") is False

    rpc.call(
        "onepassword.connect",
        {"mode": "brokered_oauth", "account_label": "Personal Vault", "pairing_token": "tok-ws-1"},
    )
    fake_openai.reply("Checked status.")
    fake_openai.reply("Plain reply.")

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Please log in to Linear with @1Password")
    first_prompt = str(conversation(fake_openai.requests[0])[-1]["content"])
    assert "RequestOnePasswordLogins" in first_prompt
    assert "FillOnePasswordLogin" in first_prompt
    assert "GetOnePasswordStatus" in first_prompt

    rpc.submit(session, "Summarize what we just did")
    second_prompt = str(conversation(fake_openai.requests[1])[-1]["content"])
    assert "RequestOnePasswordLogins" not in second_prompt


def test_end_to_end_approve_resume_fill_with_totp_and_zero_secret_leaks(
    fake_openai: FakeOpenAI,
    fake_cloud_computer: FakeCloudComputer,
    rpc: Rpc,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    name_cloud_computer()
    rpc.call(
        "onepassword.connect",
        {"mode": "local_desktop_relay", "account_label": "Work", "pairing_token": "tok-ws-2"},
    )
    secret_password = "ultra-secret-broker-password-77"
    secret_totp = "314159"

    fake_openai.reply(
        _request_tool_call(
            call_id="call-op-req",
            goal="Open Linear workspace",
            reason="Need Linear credentials + 2FA to view sprints",
            site="Linear",
            origin="https://app.linear.app",
            label="Work Linear",
            parts=["username", "password", "totp"],
        )
    )
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Sign me in to Linear with @1Password")
    [asked] = _request_cards(events)
    assert asked["status"] == "pending"
    assert rpc.call("onepassword.list_requests", {"session_id": session})["requests"] == [asked]

    # Queue fill step and reply before approving so the resumed turn completes smoothly.
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "cloud-computer",
                "toolName": "FillOnePasswordLogin",
                "arguments": {
                    "request_id": asked["id"],
                    "origin": "https://app.linear.app",
                    "username_field": {"label": "Email"},
                    "password_field": {"label": "Password"},
                    "totp_field": {"selector": "input.otp"},
                },
            },
            call_id="call-op-fill",
        )
    )
    fake_openai.reply("Signed in to Linear via 1Password.")
    approved = rpc.call(
        "onepassword.approve_login",
        {
            "request_id": asked["id"],
            "credentials": [
                {
                    "origin": "https://app.linear.app",
                    "username": "dev@acme.test",
                    "password": secret_password,
                    "totp": secret_totp,
                }
            ],
        },
    )["request"]
    assert approved["status"] == "approved"
    assert secret_password not in repr(approved)
    assert secret_totp not in repr(approved)

    resumed_events = rpc.events_until_complete(session_id=session)
    assert any(c["status"] == "filled" for c in _request_cards(resumed_events))

    fill_requests = [r for r in fake_cloud_computer.requests if r.path == "/browser/fill-private"]
    assert len(fill_requests) == 1
    assert [f["kind"] for f in fill_requests[0].body["fields"]] == ["username", "password", "otp"]

    all_text = repr(events) + repr(resumed_events)
    assert secret_password not in all_text and secret_totp not in all_text
    assert all(
        secret_password not in r.getMessage() and secret_totp not in r.getMessage()
        for r in caplog.records
    )
    with connect() as db:
        row = store.find_request(db, asked["id"])
        assert row is not None and row.status == "filled"


def test_decline_with_form_fallback_and_retry_fill_recovery(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    name_cloud_computer()
    rpc.call(
        "onepassword.connect",
        {"mode": "local_desktop_relay", "account_label": "Work", "pairing_token": "tok-ws-3"},
    )
    session = rpc.call("session.create")["session_id"]

    fake_openai.reply(
        _request_tool_call(
            call_id="call-dec",
            goal="Log in to GitHub",
            reason="Need GitHub access",
            site="GitHub",
            origin="https://github.com",
            label="GH",
            parts=["username", "password"],
        )
    )
    events = rpc.submit(session, "Open GitHub with @1Password")
    [asked] = _request_cards(events)

    fake_openai.reply("Understood, I can show the login form instead.")
    declined = rpc.call(
        "onepassword.decline_login",
        {"request_id": asked["id"], "fallback_to_form": True},
    )["request"]
    assert declined["status"] == "declined"
    resumed = rpc.events_until_complete(session_id=session)
    assert any(e["type"] == "message.complete" for e in resumed)
    assert "RequestUserForm" in str(conversation(fake_openai.requests[-1])[-1]["content"])

    with pytest.raises(RpcError):
        rpc.call(
            "onepassword.approve_login",
            {
                "request_id": asked["id"],
                "credentials": [{"origin": "https://github.com", "password": "pw"}],
            },
        )

    fake_openai.reply(
        _request_tool_call(
            call_id="call-int",
            goal="Log in to Stripe",
            reason="Inspect Stripe dashboard",
            site="Stripe",
            origin="https://dashboard.stripe.com",
            label="Stripe",
            parts=["username", "password"],
        )
    )
    [asked2] = _request_cards(rpc.submit(session, "Check Stripe with @1Password"))
    with connect() as db:
        store.approve_request(db, asked2["id"], now=1_010.0)
        onepassword_leases.grant(
            request_id=asked2["id"],
            session_id=session,
            origin="https://dashboard.stripe.com",
            now=1_010.0,
            secrets=SecretParts(username="ada@stripe.com", password="stripe-temp-secret-pw"),
        )
        store.mark_filling(db, asked2["id"], now=1_012.0)
        store.mark_failed(
            db,
            asked2["id"],
            error_code="extension_sleeping",
            error_message="Extension sleeping.",
            now=1_015.0,
        )

    assert onepassword_leases.active_count(1_015.0) == 1
    retried = rpc.call("onepassword.retry_fill", {"request_id": asked2["id"]})["request"]
    assert retried["status"] == "approved"
    assert retried["error_code"] is None

    fake_openai.reply("Starting fresh.")
    rpc.submit(session, "Never mind, check weather instead")
    assert rpc.call("onepassword.status")["active_leases"] == 0
    with connect() as db:
        assert [t for t in tasks.list_tasks(db, session) if t.status == "waiting"] == []


def test_session_interrupt_ends_pending_card_and_revokes_leases(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    name_cloud_computer()
    rpc.call(
        "onepassword.connect",
        {"mode": "local_desktop_relay", "account_label": "Work", "pairing_token": "tok-ws-4"},
    )
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        _request_tool_call(
            call_id="call-stop",
            goal="Log in to Vercel",
            reason="Inspect Vercel deployments",
            site="Vercel",
            origin="https://vercel.com",
            label="Vercel",
            parts=["username", "password"],
        )
    )
    [asked3] = _request_cards(rpc.submit(session, "Open Vercel with @1Password"))
    with connect() as db:
        onepassword_leases.grant(
            request_id=asked3["id"],
            session_id=session,
            origin="https://vercel.com",
            now=2_000.0,
            secrets=SecretParts(password="vercel-secret-pw"),
        )
    assert onepassword_leases.active_count(2_000.0) == 1
    rpc.call("session.interrupt", {"session_id": session})
    assert rpc.call("onepassword.status")["active_leases"] == 0
    with connect() as db:
        ended3 = store.find_request(db, asked3["id"])
        assert ended3 is not None and ended3.status == "ended"
