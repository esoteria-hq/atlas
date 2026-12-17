"""Tests for #32: smart browser-to-connector handoff, auto-close on connect, QR sign-in
extraction + Google QR card, active-tab handback sync, and WebAuthn multi-account selection."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from atlas.api import screen_control, take_over_connect
from atlas.api.task_views import take_over_details
from atlas.qr_sign_in import classify_qr_sign_in, extract_qr_from_text
from tests.api.rpc import Rpc


def test_qr_classification_distinguishes_google_phone_and_rejects_unsafe_urls() -> None:
    google = classify_qr_sign_in(
        "https://accounts.google.com/signin/v2/qr?challenge=abc123",
        page_url="https://accounts.google.com/v3/signin",
    )
    assert google is not None
    assert google.kind == "google_phone"
    assert google.domain == "accounts.google.com"
    assert "phone" in google.label.lower()

    generic = extract_qr_from_text(
        "Scan or open https://discord.com/ra/token-xyz to sign in.",
        page_url="https://discord.com/login",
    )
    assert generic is not None
    assert generic.kind == "link"
    assert generic.url == "https://discord.com/ra/token-xyz"

    assert classify_qr_sign_in("javascript:alert(1)") is None
    assert classify_qr_sign_in("otpauth://totp/Example?secret=ABC") is None
    assert classify_qr_sign_in("http://insecure.example.com/login") is None
    assert classify_qr_sign_in("https://user:pass@example.com/login") is None


def test_take_over_details_attaches_connector_and_qr_prompt() -> None:
    details = take_over_details(
        {
            "instruction": "Sign in to GitHub",
            "reason": "auth",
            "url": "https://github.com/login",
            "qr_url": "https://accounts.google.com/signin/v2/qr?challenge=9f3a",
        }
    )
    assert details.purpose == "sign-in"
    connector = next((o for o in details.offers if o.kind == "connector"), None)
    qr = next((o for o in details.offers if o.kind == "google_phone"), None)
    assert connector is not None
    assert connector.connector == "github"
    assert connector.connector_name == "GitHub"
    assert connector.site_url == "https://github.com/login"
    assert qr is not None
    assert qr.domain == "accounts.google.com"


def test_screen_hand_back_forwards_active_tab_id_and_webauthn_select_rpc(
    rpc: Rpc, fake_cloud_computer: object, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert isolated_home.exists()
    created = rpc.call("session.create", {})
    session_id = created["session_id"]

    hand_back_mock = AsyncMock(return_value=None)
    if hasattr(fake_cloud_computer, "hand_back"):
        monkeypatch.setattr(fake_cloud_computer, "hand_back", hand_back_mock)

    res = rpc.call(
        "screen.hand_back",
        {
            "session_id": session_id,
            "continue_session": False,
            "ending": "done",
            "active_tab_id": "tab-oauth-3",
        },
    )
    assert res["holder"] == "atlas"
    assert res["active_tab_id"] == "tab-oauth-3"

    selected = rpc.call(
        "screen.webauthn_select",
        {
            "session_id": session_id,
            "challenge_id": "chal-1",
            "credential_id": "cred-work-1",
            "status": "selected",
        },
    )
    assert selected["status"] == "selected"
    assert selected["credential_id"] == "cred-work-1"

    timed_out = rpc.call(
        "screen.webauthn_select",
        {
            "session_id": session_id,
            "challenge_id": "chal-2",
            "status": "no_key_timeout",
        },
    )
    assert timed_out["status"] == "no_key_timeout"
    assert "No security key detected" in timed_out["message"]


def test_auto_close_take_overs_for_provider_resumes_matching_sign_in_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    from atlas.store import db, sessions, task_directions, tasks

    conn = db.connect()
    try:
        now = 1_700_000_000.0
        sessions.create_session(conn, "s-auto", source="chat", model="test", now=now)
        msg_id = sessions.add_message(
            conn, "s-auto", sessions.Message("user", "Check my GitHub PRs"), now=now
        )
        task = tasks.begin(
            conn,
            session_id="s-auto",
            message_id=msg_id,
            instruction="Check GitHub PRs",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=now,
        )
        sessions.add_message(
            conn,
            "s-auto",
            sessions.Message(
                "assistant",
                "",
                tool_calls=(
                    sessions.ToolCall(
                        "call-gh-1",
                        "RequestTakeOver",
                        json.dumps(
                            {
                                "instruction": "Sign in to GitHub",
                                "reason": "auth",
                                "url": "https://github.com/login",
                            }
                        ),
                    ),
                ),
            ),
            now=now,
            task_id=task.id,
        )
        sessions.add_message(
            conn,
            "s-auto",
            sessions.Message(
                "tool",
                json.dumps({"message": "Asked", "waiting_for": "user"}),
                tool_call_id="call-gh-1",
                tool_name="RequestTakeOver",
            ),
            now=now,
            task_id=task.id,
        )
        conn.execute(
            "INSERT INTO task_steps (task_id, call_id, name, arguments, status, output) "
            "VALUES (?, 'call-gh-1', 'RequestTakeOver', ?, 'completed', ?)",
            (
                task.id,
                json.dumps(
                    {
                        "instruction": "Sign in to GitHub",
                        "reason": "auth",
                        "url": "https://github.com/login",
                    }
                ),
                json.dumps({"message": "Asked", "waiting_for": "user"}),
            ),
        )
        tasks.pause(conn, task, "sign-in")
        conn.execute("UPDATE tasks SET status = 'waiting' WHERE id = ?", (task.id,))
        conn.commit()

        class _FakeDesk:
            def restate(self, asks: tuple[str, ...]) -> None:
                pass

        resumed = take_over_connect.close_take_overs_for_provider(
            screen_control.HandBackUsing(conn, _FakeDesk(), None),  # pyright: ignore[reportArgumentType] - minimal stub desk/agent for store-level hand-back test
            "github",
            now=now + 5.0,
        )
        assert resumed == [task.id]
        updated = tasks.find(conn, task.id)
        assert updated is not None and updated.status == "ready"
        instructions = task_directions.rep_instructions(conn, updated)
        assert any("connected github directly" in text.lower() for text in instructions)
    finally:
        conn.close()
