"""HTTP routes for the global emergency stop (`GET`, `POST`, `DELETE /emergency-stop`):
authentication, live cancellation, rolling spend summary, and persistence across app restarts."""

import uuid
from contextlib import closing
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import auth
from atlas.api.app import create_app
from atlas.store import db, sessions, tasks, usage
from tests.fakes.clock import MovableClock

TOKEN = "emergency-stop-test-token"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def _seed_running_task(now: float) -> str:
    with closing(db.connect()) as database:
        session_id = uuid.uuid4().hex
        sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=now)
        msg_id = sessions.add_message(
            database, session_id, sessions.Message("user", "Work"), now=now
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=msg_id,
            instruction="Work",
            trigger="chat",
            toolset="chat",
            owner="engine",
            now=now,
        )
        usage.record_usage(
            database,
            session_id,
            task="run",
            model="gpt-6-luna",
            usage=usage.Usage(input_tokens=500, output_tokens=100, cost_usd=0.75),
            now=now,
            call_id=None,
        )
        return task.id


def test_emergency_stop_routes_require_profile_token() -> None:
    auth.save_token(TOKEN)
    app = create_app()
    client = TestClient(app)

    assert client.get("/emergency-stop").status_code == 401
    assert client.post("/emergency-stop", json={"reason": "test"}).status_code == 401
    assert client.delete("/emergency-stop").status_code == 401


def test_emergency_stop_http_lifecycle_persists_across_app_restart() -> None:
    auth.save_token(TOKEN)
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(
        "execution:\n  hourly_spend_cap_usd: 2.0\n  daily_spend_cap_usd: 15.0\n"
    )
    clock = MovableClock(datetime(2026, 12, 10, 9, 0, tzinfo=UTC))
    now = clock().timestamp()
    task_id = _seed_running_task(now)

    app = create_app(clock=clock)
    with TestClient(app) as client:
        status_res = client.get("/emergency-stop", headers=HEADERS)
        assert status_res.status_code == 200
        body = status_res.json()
        assert body["active"] is False
        assert body["spend"]["hourly_spent_usd"] == 0.75
        assert body["spend"]["hourly_cap_usd"] == 2.0
        assert body["spend"]["daily_spent_usd"] == 0.75
        assert body["spend"]["daily_cap_usd"] == 15.0

        engage_res = client.post(
            "/emergency-stop",
            headers=HEADERS,
            json={"reason": "Runaway spend", "engaged_by": "oncall"},
        )
        assert engage_res.status_code == 200
        engaged = engage_res.json()
        assert engaged["active"] is True
        assert engaged["reason"] == "Runaway spend"
        assert engaged["engaged_by"] == "oncall"
        assert engaged["engaged_at"] == now
        assert engaged["stopped_tasks"] == 1

    # Fresh app instance simulates an engine restart; emergency stop stays active.
    restarted_app = create_app(clock=clock)
    with TestClient(restarted_app) as client:
        after_restart = client.get("/emergency-stop", headers=HEADERS)
        assert after_restart.status_code == 200
        persisted = after_restart.json()
        assert persisted["active"] is True
        assert persisted["reason"] == "Runaway spend"

        release_res = client.delete("/emergency-stop", headers=HEADERS)
        assert release_res.status_code == 200
        released = release_res.json()
        assert released["active"] is False
        assert released["released_at"] == now

    with closing(db.connect()) as database:
        found = tasks.find(database, task_id)
        assert found is not None
        assert found.status == "stopped"
        assert bool(found.stop_requested) is True
