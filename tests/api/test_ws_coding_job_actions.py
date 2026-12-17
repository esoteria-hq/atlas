"""WebSocket tests for cross-chat `coding_job.list`, failed-card `error`, `coding_job.diff`,
`coding_job.reply`, `coding_job.open_folder`, and `secret_names` on open-source harnesses."""

from __future__ import annotations

import base64
import time
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from atlas import config, paths
from atlas.coding_job_results import Result
from atlas.harness import own_model
from atlas.store import coding_jobs, model_keys, sessions, tasks
from atlas.store.coding_jobs import Job
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_model_providers import FakeProviders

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
    secret_names: tuple[str, ...] = (),
) -> str:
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
            secret_names=secret_names,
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
        return task.id


def _register_cloud_job(
    fake_cloud_computer: FakeCloudComputer, session_id: str, task_id: str, job_id: str
) -> None:
    fake_cloud_computer._coding_owners[job_id] = (session_id, task_id)  # pyright: ignore[reportPrivateUsage] - seeds an owned cloud job for the reply test
    fake_cloud_computer.coding_attachments[job_id] = []
    fake_cloud_computer.coding_jobs[job_id] = {
        "job_id": job_id,
        "state": "working",
        "branch": f"atlas/{job_id}",
        "commits": [],
        "summary": "",
        "error": None,
        "started_at": 100.0,
        "ended_at": None,
        "work": None,
    }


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
        mcp = cast(dict[str, str], seen[2][1]["mcp"])
        assert mcp["url"].endswith("/mcp")
        assert len(mcp["token"]) >= 20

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


def _configure_anthropic_messages_relay(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    relay_url = "https://atlas.example.com/model-relay/dana/v1"
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {relay_url}\n")
    claude_key = "sk-ant-api03-reply-wire-test-key"
    own_model.use_http(FakeProviders(keys={claude_key}))
    with connect() as conn:
        model_keys.save(
            conn, "anthropic", "claude-sonnet-5-5", SecretStr(claude_key), now=time.time()
        )
    return relay_url


def test_coding_job_reply_resolves_messages_wire_on_mac(
    client: TestClient,
    rpc: Rpc,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    relay_url = _configure_anthropic_messages_relay(monkeypatch)
    try:
        mac_seen: list[Json] = []

        def handler(method: str, params: Json) -> Json:
            if method == "coding.reply":
                mac_seen.append(params)
                return {
                    "job_id": params["job_id"],
                    "state": "working",
                    "folder": f"~/Atlas/coding-jobs/{params['job_id']}",
                    "restarted": True,
                }
            raise AssertionError(f"unexpected method {method}")

        with (
            mac_on_the_line(client, "mac_commands") as mac,
            mac.serving(cast(Any, _Responder(handler))),
        ):
            _seed_job(
                session_id="chat-mac-msg",
                job_id="job-e1111111e1111111",
                title="Mac Pi job",
                place="mac",
                agent="pi",
                device_id="mac-1",
            )
            rpc.call(
                "coding_job.reply",
                {
                    "job_id": "job-e1111111e1111111",
                    "text": "Continue on Mac",
                    "mode": "queue",
                    "request_key": "req-mac-msg",
                },
            )

        assert len(mac_seen) == 1
        assert mac_seen[0]["relay"]["base_url"] == relay_url
        assert mac_seen[0]["relay"]["wire"] == "messages"
        assert mac_seen[0]["relay"]["token"]
    finally:
        own_model.use_http(None)


def test_coding_job_reply_resolves_messages_wire_on_cloud_and_respects_provider_keys(
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    relay_url = _configure_anthropic_messages_relay(monkeypatch)
    try:
        pi_task = _seed_job(
            session_id="chat-cloud-pi",
            job_id="job-e2222222e2222222",
            title="Cloud Pi job",
            place="cloud_computer",
            agent="pi",
        )
        _register_cloud_job(fake_cloud_computer, "chat-cloud-pi", pi_task, "job-e2222222e2222222")
        ownkey_task = _seed_job(
            session_id="chat-cloud-pi-ownkey",
            job_id="job-e3333333e3333333",
            title="Cloud Pi with own key",
            place="cloud_computer",
            agent="pi",
            secret_names=("ANTHROPIC_API_KEY",),
        )
        _register_cloud_job(
            fake_cloud_computer, "chat-cloud-pi-ownkey", ownkey_task, "job-e3333333e3333333"
        )
        rpc.call(
            "coding_job.reply",
            {
                "job_id": "job-e2222222e2222222",
                "text": "Continue on cloud",
                "mode": "queue",
                "request_key": "req-cloud-pi",
            },
        )
        rpc.call(
            "coding_job.reply",
            {
                "job_id": "job-e3333333e3333333",
                "text": "Continue with own key",
                "mode": "queue",
                "request_key": "req-cloud-ownkey",
            },
        )
        replies = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"]
        assert len(replies) == 2
        assert replies[0]["model_relay"]["base_url"] == relay_url
        assert replies[0]["model_relay"]["wire"] == "messages"
        assert replies[0]["model_relay"]["token"]
        assert "model_relay" not in replies[1]

        real_setting = config.setting

        def _without_model_relay(name: str) -> object:
            return None if name == "model_relay" else real_setting(name)

        monkeypatch.setattr(config, "setting", _without_model_relay)
        atlas_task = _seed_job(
            session_id="chat-cloud-atlas",
            job_id="job-e4444444e4444444",
            title="Cloud Atlas job",
            place="cloud_computer",
            agent="atlas",
        )
        _register_cloud_job(
            fake_cloud_computer, "chat-cloud-atlas", atlas_task, "job-e4444444e4444444"
        )
        rpc.call(
            "coding_job.reply",
            {
                "job_id": "job-e2222222e2222222",
                "text": "Pi works without relay",
                "mode": "queue",
                "request_key": "req-cloud-pi-norelay",
            },
        )
        last_reply = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/reply"][-1]
        assert "model_relay" not in last_reply
        with pytest.raises(RpcError):
            rpc.call(
                "coding_job.reply",
                {
                    "job_id": "job-e4444444e4444444",
                    "text": "Atlas needs relay",
                    "mode": "queue",
                    "request_key": "req-cloud-atlas-norelay",
                },
            )
    finally:
        own_model.use_http(None)
