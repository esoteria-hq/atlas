"""WebSocket tests for cross-chat `coding_job.list`, failed-card `error`, `coding_job.diff`,
`coding_job.reply`, `coding_job.open_folder`, and `secret_names` on open-source harnesses."""

from __future__ import annotations

from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas.coding_job_results import Result
from atlas.store import coding_jobs, sessions, tasks
from atlas.store.coding_jobs import Job
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc, RpcError

type Json = dict[str, Any]


class _Responder:
    def __init__(self, handler: Any) -> None:
        self._handler = handler

    def answer(self, frame: Json) -> Json:
        return {
            "type": "answer",
            "id": frame["id"],
            "result": self._handler(frame["method"], frame["params"]),
        }


def _seed_job(
    *,
    session_id: str,
    job_id: str,
    title: str,
    place: str = "mac",
    agent: str = "pi",
    device_id: str | None = None,
    started_at: float = 100.0,
    error: str | None = None,
) -> None:
    with connect() as conn:
        sessions.create_session(conn, session_id, source="chat", model="gpt-5", now=started_at)
        task = tasks.begin(
            conn,
            session_id=session_id,
            message_id=1,
            instruction=title,
            trigger="chat",
            toolset="chat",
            owner="test",
            now=started_at,
        )
        job = Job(
            job_id=job_id,
            task_id=task.id,
            agent=agent,
            place=cast(Any, place),
            repo="acme/app",
            title=title,
            work_branch=f"atlas/{job_id}",
            started_at=started_at,
            result=None,
            device_id=device_id,
            platform="linux" if place == "mac" else None,
        )
        coding_jobs.started(conn, job, give_up_at=started_at + 3600)
        if error is not None:
            coding_jobs.heard(
                conn,
                job_id,
                Result(state="failed", branch=f"atlas/{job_id}", error=error),
                now=started_at + 5,
            )


def test_coding_job_list_across_chats_and_failed_error_field(rpc: Rpc) -> None:
    _seed_job(
        session_id="chat-a",
        job_id="job-aaaa1111aaaa1111",
        title="Older job",
        started_at=100.0,
    )
    _seed_job(
        session_id="chat-b",
        job_id="job-bbbb2222bbbb2222",
        title="Failed Pi job",
        started_at=200.0,
        error="Pi isn't installed on this computer.\nInstall pi first.",
    )

    single = rpc.call("coding_job.list", {"session_id": "chat-b"})
    assert [card["id"] for card in single["cards"]] == ["job-bbbb2222bbbb2222"]
    assert single["cards"][0]["error"] == "Pi isn't installed on this computer. Install pi first."

    across = rpc.call("coding_job.list", {})
    assert [card["id"] for card in across["cards"]] == [
        "job-bbbb2222bbbb2222",
        "job-aaaa1111aaaa1111",
    ]
    assert across["cards"][0]["session_id"] == "chat-b"
    assert across["cards"][1]["session_id"] == "chat-a"
    assert across["cards"][1]["error"] is None


def test_coding_job_diff_open_folder_and_direct_reply(client: TestClient, rpc: Rpc) -> None:
    job_id = "job-cccc3333cccc3333"
    seen: list[tuple[str, Json]] = []

    def handler(method: str, params: Json) -> Json:
        seen.append((method, params))
        if method == "coding.diff":
            return {
                "job_id": job_id,
                "files": [{"path": "src/app.py", "added": 4, "removed": 1, "binary": False}],
                "patch": "@@ -1 +1,4 @@\n-old\n+new\n",
                "truncated": False,
            }
        if method == "coding.open_folder":
            return {"job_id": job_id, "opened": True}
        if method == "coding.reply":
            return {
                "job_id": job_id,
                "state": "working",
                "folder": "~/Atlas/coding-jobs/" + job_id,
                "restarted": True,
            }
        raise AssertionError(f"unexpected method {method}")

    with (
        mac_on_the_line(client, "mac_commands") as mac,
        mac.serving(cast(Any, _Responder(handler))),
    ):
        _seed_job(
            session_id="chat-c",
            job_id=job_id,
            title="Fix auth",
            place="mac",
            agent="pi",
            device_id="mac-1",
            error="Timed out waiting for tests",
        )

        diff = rpc.call("coding_job.diff", {"job_id": job_id})
        assert diff["unavailable"] is None
        assert diff["files"] == [{"path": "src/app.py", "added": 4, "removed": 1, "binary": False}]
        assert "+new" in diff["patch"]

        opened = rpc.call("coding_job.open_folder", {"job_id": job_id})
        assert opened == {"opened": True}

        replied = rpc.call(
            "coding_job.reply",
            {
                "job_id": job_id,
                "text": "Retry with increased test timeout",
                "mode": "steer",
                "request_key": "req-reply-1",
            },
        )
        assert replied["card"]["id"] == job_id
        assert replied["card"]["state"] == "working"
        assert replied["card"]["error"] is None
        assert [m for m, _ in seen] == ["coding.diff", "coding.open_folder", "coding.reply"]
        assert seen[2][1]["prompt"] == "Retry with increased test timeout"

    # Once the device disconnects, diff answers gracefully with unavailable.
    offline_diff = rpc.call("coding_job.diff", {"job_id": job_id})
    assert offline_diff["unavailable"] is not None

    # Cloud jobs cannot open a local folder.
    cloud_job = "job-dddd4444dddd4444"
    _seed_job(
        session_id="chat-d",
        job_id=cloud_job,
        title="Cloud job",
        place="cloud_computer",
        agent="atlas",
    )
    with pytest.raises(RpcError):
        rpc.call("coding_job.open_folder", {"job_id": cloud_job})
