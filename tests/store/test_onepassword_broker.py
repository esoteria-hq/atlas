"""Tests for SQLite 1Password login request store and lifecycle registration."""

from __future__ import annotations

import sqlite3

import pytest

from atlas.store import onepassword_broker as store
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session
from atlas.store.tasks import begin


@pytest.fixture
def database_and_task() -> tuple[sqlite3.Connection, str]:
    conn = connect()
    create_session(conn, "sess-1", source="chat", model="gpt-6-luna", now=100.0)
    message_id = add_message(conn, "sess-1", Message("user", "Sign in to Linear"), now=100.0)
    task = begin(
        conn,
        session_id="sess-1",
        message_id=message_id,
        instruction="Sign in to Linear",
        trigger="chat",
        toolset="chat",
        owner="eng-1",
        now=100.0,
    )
    return conn, task.id


def test_create_list_find_and_zero_secret_columns(
    database_and_task: tuple[sqlite3.Connection, str],
) -> None:
    database, task_id = database_and_task
    cols = {
        row[1]
        for row in database.execute("PRAGMA table_info(onepassword_login_requests)").fetchall()
    }
    assert cols == {
        "id",
        "session_id",
        "task_id",
        "tool_call_id",
        "goal",
        "reason",
        "requested_logins_json",
        "status",
        "expires_at",
        "error_code",
        "error_message",
        "created_at",
        "updated_at",
    }
    assert not (cols & {"password", "totp", "secret", "username", "credentials"})

    created = store.create_request(
        database,
        spec=store.NewLoginRequest(
            request_id="req-1",
            session_id="sess-1",
            task_id=task_id,
            tool_call_id="call-1",
            goal="Check billing invoices",
            reason="Sign in to Linear billing portal",
            logins=[
                store.RequestedLoginSpec(
                    site="Linear",
                    origin="https://app.linear.app",
                    label="Linear Work",
                    parts=("username", "password", "totp"),
                )
            ],
            expires_at=700.0,
        ),
        now=100.0,
    )
    assert created.status == "pending"
    assert created.logins[0].origin == "https://app.linear.app"
    assert created.logins[0].parts == ("username", "password", "totp")

    by_id = store.find_request(database, "req-1")
    assert by_id == created
    by_call = store.of_call(database, "sess-1", "call-1")
    assert by_call == created
    listed = store.list_requests(database, session_id="sess-1")
    assert listed == [created]


def test_state_transitions_and_retry_fill(
    database_and_task: tuple[sqlite3.Connection, str],
) -> None:
    database, task_id = database_and_task
    store.create_request(
        database,
        spec=store.NewLoginRequest(
            request_id="req-flow",
            session_id="sess-1",
            task_id=task_id,
            tool_call_id="call-flow",
            goal="Log in",
            reason="Need dashboard access",
            logins=[
                store.RequestedLoginSpec(
                    site="GitHub",
                    origin="https://github.com",
                    label="GitHub",
                    parts=("username", "password"),
                )
            ],
            expires_at=700.0,
        ),
        now=100.0,
    )

    # Illegal transition pending -> filled is rejected by lifecycle state machine.
    assert store.mark_filled(database, "req-flow", now=110.0) is None

    approved = store.approve_request(database, "req-flow", now=105.0)
    assert approved is not None and approved.status == "approved"

    filling = store.mark_filling(database, "req-flow", now=106.0)
    assert filling is not None and filling.status == "filling"

    failed = store.mark_failed(
        database,
        "req-flow",
        error_code="extension_sleeping",
        error_message="1Password desktop extension did not respond.",
        now=107.0,
    )
    assert failed is not None
    assert failed.status == "failed"
    assert failed.error_code == "extension_sleeping"

    retried = store.retry_fill(database, "req-flow", now=108.0)
    assert retried is not None
    assert retried.status == "approved"
    assert retried.error_code is None
    assert retried.error_message is None

    filling_again = store.mark_filling(database, "req-flow", now=109.0)
    assert filling_again is not None and filling_again.status == "filling"
    filled = store.mark_filled(database, "req-flow", now=110.0)
    assert filled is not None and filled.status == "filled"

    # Settled request cannot be declined or approved afterward.
    assert store.decline_request(database, "req-flow", now=120.0) is None
    assert store.approve_request(database, "req-flow", now=120.0) is None


def test_decline_expire_and_end_waiting(
    database_and_task: tuple[sqlite3.Connection, str],
) -> None:
    database, task_id = database_and_task
    store.create_request(
        database,
        spec=store.NewLoginRequest(
            request_id="req-dec",
            session_id="sess-1",
            task_id=task_id,
            tool_call_id="call-dec",
            goal="Goal",
            reason="Reason",
            logins=[
                store.RequestedLoginSpec(
                    site="Stripe",
                    origin="https://dashboard.stripe.com",
                    label="Stripe",
                    parts=("username", "password"),
                )
            ],
            expires_at=700.0,
        ),
        now=100.0,
    )
    declined = store.decline_request(database, "req-dec", now=105.0)
    assert declined is not None and declined.status == "declined"

    store.create_request(
        database,
        spec=store.NewLoginRequest(
            request_id="req-exp",
            session_id="sess-1",
            task_id=task_id,
            tool_call_id="call-exp",
            goal="Goal",
            reason="Reason",
            logins=[
                store.RequestedLoginSpec(
                    site="Vercel",
                    origin="https://vercel.com",
                    label="Vercel",
                    parts=("username", "password"),
                )
            ],
            expires_at=700.0,
        ),
        now=100.0,
    )
    assert store.approve_request(database, "req-exp", now=105.0) is not None
    expired = store.mark_expired(database, "req-exp", now=705.0)
    assert expired is not None
    assert expired.status == "expired"
    assert expired.error_code == "approval_expired"

    store.create_request(
        database,
        spec=store.NewLoginRequest(
            request_id="req-end",
            session_id="sess-1",
            task_id=task_id,
            tool_call_id="call-end",
            goal="Goal",
            reason="Reason",
            logins=[
                store.RequestedLoginSpec(
                    site="Figma",
                    origin="https://www.figma.com",
                    label="Figma",
                    parts=("username", "password"),
                )
            ],
            expires_at=700.0,
        ),
        now=100.0,
    )
    ended = store.end_waiting_requests(database, "sess-1", now=115.0)
    assert [row.id for row in ended] == ["req-end"]
    assert ended[0].status == "ended"
