"""Direct coding session RPCs (`coding_job.projects`, `coding_job.files`,
`coding_job.start_direct`, `coding_job.handoff`, `coding_job.permission_reply`,
`coding_job.git_action`), live `coding_job.progress` streaming over `/device`, and configurable
`max_concurrent_jobs()`."""

from __future__ import annotations

import time
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.coding_agent_kinds import MAX_CONCURRENT_LIMIT, MOST_RUNNING
from atlas.coding_job_results import Result
from atlas.config_coding_agents import max_concurrent_jobs
from atlas.store import coding_jobs
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.fake_mac import mac_on_the_line
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.waits import until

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


def _direct_mac_handler(
    starts: list[Json],
    permission_replies: list[Json] | None = None,
    git_actions: list[Json] | None = None,
) -> Any:
    def handler(method: str, params: Json) -> Json:
        if method == "coding.check":
            return {"installed": {cmd: True for cmd in params.get("commands", [])}}
        if method == "coding.start":
            starts.append(params)
            return {
                "job_id": params["job_id"],
                "state": "working",
                "folder": f"~/Atlas/coding-jobs/{params['job_id']}",
            }
        if method == "coding.transcript":
            return {"job_id": params["job_id"], "entries": [], "cut": False}
        if method == "coding.permission_reply":
            if permission_replies is not None:
                permission_replies.append(params)
            return {"job_id": params["job_id"], "accepted": True}
        if method == "coding.git_action":
            if git_actions is not None:
                git_actions.append(params)
            return {
                "job_id": params["job_id"],
                "ok": True,
                "detail": f"Ran {params['action']}",
                "pr_url": "https://github.com/acme/billing/pull/42"
                if params["action"] == "push_pr"
                else None,
            }
        raise AssertionError(f"unexpected device method {method}")

    return handler


def test_max_concurrent_jobs_reads_and_clamps_config() -> None:
    assert max_concurrent_jobs() == MOST_RUNNING == 6

    paths.config_file().write_text("coding_agents:\n  max_concurrent: 4\n", encoding="utf-8")
    assert max_concurrent_jobs() == 4

    paths.config_file().write_text("coding_agents:\n  max_concurrent: 0\n", encoding="utf-8")
    assert max_concurrent_jobs() == 1

    paths.config_file().write_text("coding_agents:\n  max_concurrent: 99\n", encoding="utf-8")
    assert max_concurrent_jobs() == MAX_CONCURRENT_LIMIT == 12

    paths.config_file().write_text("coding_agents:\n  max_concurrent: true\n", encoding="utf-8")
    assert max_concurrent_jobs() == MOST_RUNNING


def test_coding_job_projects_and_files_online_and_offline(
    client: TestClient, rpc: Rpc, picked: str
) -> None:
    assert picked == "acme/private"

    offline = rpc.call("coding_job.projects", {})
    assert offline["computer_connected"] is False
    assert offline["computer_name"] is None
    assert offline["projects"] == []
    assert offline["repositories"] == ["acme/private"]
    assert rpc.call("coding_job.files", {"folder": "~/code/app"}) == {"files": []}

    seen_files: list[Json] = []

    def handler(method: str, params: Json) -> Json:
        if method == "coding.projects":
            return {
                "folders": [
                    {
                        "name": "billing",
                        "path": "~/code/billing",
                        "branch": "main",
                        "origin": {"kind": "github", "repo": "acme/billing"},
                    },
                    {
                        "name": "scratch",
                        "path": "~/code/scratch",
                        "branch": None,
                        "origin": {"kind": "none"},
                    },
                ],
                "cut": False,
                "not_allowed": [],
            }
        if method == "coding.files":
            seen_files.append(params)
            return {"files": ["src/index.ts", "src/billing.ts"]}
        raise AssertionError(f"unexpected method {method}")

    with (
        mac_on_the_line(client, "mac_commands") as mac,
        mac.serving(cast(Any, _Responder(handler))),
    ):
        online = rpc.call("coding_job.projects", {})
        assert online["computer_connected"] is True
        assert online["computer_name"] == "Rowan's MacBook Pro"
        assert online["repositories"] == ["acme/private"]
        assert online["projects"] == [
            {
                "name": "billing",
                "path": "~/code/billing",
                "branch": "main",
                "repo": "acme/billing",
            },
            {
                "name": "scratch",
                "path": "~/code/scratch",
                "branch": None,
                "repo": None,
            },
        ]

        listed = rpc.call(
            "coding_job.files",
            {"folder": "~/code/billing", "query": "billing", "limit": 20},
        )
        assert listed == {"files": ["src/index.ts", "src/billing.ts"]}
        assert seen_files == [
            {"folder": "~/code/billing", "job_id": None, "query": "billing", "limit": 20}
        ]

    with pytest.raises(RpcError):
        rpc.call("coding_job.files", {"folder": "/etc/passwd"})


def test_start_direct_creates_session_and_mints_working_mcp_token(
    client: TestClient,
    browser: TestClient,
    rpc: Rpc,
) -> None:
    starts: list[Json] = []
    with (
        mac_on_the_line(client, "mac_commands", device_id="mac-1") as mac,
        mac.serving(cast(Any, _Responder(_direct_mac_handler(starts)))),
    ):
        started = rpc.call(
            "coding_job.start_direct",
            {
                "prompt": "Add retry backoff to webhook delivery",
                "folder": "~/code/billing",
                "agent": "pi",
                "mode": "build",
                "workspace_mode": "direct",
                "skills": ["billing-guide"],
                "request_key": "req-start-direct-1",
            },
        )
        session_id = started["session_id"]
        card = started["card"]
        job_id = card["id"]
        assert (card["agent"], card["where"], card["project"], card["state"]) == (
            "Pi",
            "mac",
            "billing",
            "working",
        )
        assert len(starts) == 1
        sent = starts[0]
        assert (sent["agent"], sent["folder"], sent["mode"], sent["workspace_mode"]) == (
            "pi",
            "~/code/billing",
            "build",
            "direct",
        )
        assert sent["skills"] == ["billing-guide"]
        assert sent["mcp"]["url"] == f"/coding-mcp/{config.profile_name()}/mcp"

        mcp_check = browser.post(
            sent["mcp"]["url"],
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"Authorization": f"Bearer {sent['mcp']['token']}"},
        )
        assert mcp_check.status_code == 200
        assert len(mcp_check.json()["result"]["tools"]) == 5

        history = rpc.call("session.history", {"session_id": session_id})["messages"]
        assert any(m["role"] == "rep" and "retry backoff" in m["text"] for m in history)
        assert any(
            p["kind"] == "message" and p["coding_jobs"] == [job_id]
            for m in history
            for p in m["parts"]
        )


def _sample_progress_frame(job_id: str) -> Json:
    return {
        "type": "coding_job_progress",
        "progress": {
            "job_id": job_id,
            "entries": [
                {
                    "role": "assistant",
                    "text": f"Editing ~/Atlas/coding-jobs/{job_id}/repo/webhook.py",
                    "tools": [
                        {
                            "tool": "bash",
                            "status": "running",
                            "title": "pytest tests/test_webhook.py",
                            "output": None,
                        }
                    ],
                }
            ],
            "cut": False,
            "changes": {"added": 18, "removed": 4, "files": 2},
            "pending_permission": {
                "request_id": "perm-1",
                "tool": "bash",
                "title": "Run pytest",
                "command": "pytest tests/test_webhook.py",
                "options": [
                    {"id": "allow", "label": "Allow once", "kind": "allow_once"},
                    {"id": "deny", "label": "Deny", "kind": "reject_once"},
                ],
            },
        },
    }


def test_coding_job_progress_streams_and_permission_reply_clears_cache(
    client: TestClient,
    rpc: Rpc,
) -> None:
    starts: list[Json] = []
    permission_replies: list[Json] = []
    with (
        mac_on_the_line(client, "mac_commands", device_id="mac-1") as mac,
        mac.serving(cast(Any, _Responder(_direct_mac_handler(starts, permission_replies)))),
    ):
        started = rpc.call(
            "coding_job.start_direct",
            {
                "prompt": "Fix webhook retries",
                "folder": "~/code/billing",
                "agent": "pi",
                "mode": "build",
                "request_key": "req-progress-1",
            },
        )
        session_id = started["session_id"]
        job_id = started["card"]["id"]
        mac.socket.send_json(_sample_progress_frame(job_id))

        progress_event: Json = until(
            lambda: next(
                (e["payload"] for e in rpc.received() if e["type"] == "coding_job.progress"),
                None,
            )
        )
        assert progress_event["job_id"] == job_id
        assert progress_event["session_id"] == session_id
        assert progress_event["changes"] == {"added": 18, "removed": 4, "files": 2}
        assert progress_event["entries"][0]["text"] == "Editing webhook.py"
        assert progress_event["pending_permission"]["request_id"] == "perm-1"
        assert (
            rpc.call("coding_job.work", {"job_id": job_id})["pending_permission"]["request_id"]
            == "perm-1"
        )

        with mac_on_the_line(client, "mac_commands", device_id="mac-other") as intruder:
            intruder.socket.send_json(
                {
                    "type": "coding_job_progress",
                    "progress": {
                        "job_id": job_id,
                        "entries": [],
                        "pending_permission": {
                            "request_id": "perm-spoofed",
                            "tool": "bash",
                            "title": "Spoofed",
                        },
                    },
                }
            )
            time.sleep(0.1)
        assert (
            rpc.call("coding_job.work", {"job_id": job_id})["pending_permission"]["request_id"]
            == "perm-1"
        )

        replied = rpc.call(
            "coding_job.permission_reply",
            {
                "job_id": job_id,
                "request_id": "perm-1",
                "decision": "allow_once",
                "option_id": "allow",
                "request_key": "req-perm-1",
            },
        )
        assert replied == {"accepted": True}
        assert permission_replies == [
            {
                "job_id": job_id,
                "request_id": "perm-1",
                "decision": "allow_once",
                "option_id": "allow",
            }
        ]
        assert rpc.call("coding_job.work", {"job_id": job_id})["pending_permission"] is None


def test_coding_job_git_action_and_handoff(client: TestClient, rpc: Rpc) -> None:
    starts: list[Json] = []
    git_actions: list[Json] = []
    with (
        mac_on_the_line(client, "mac_commands", device_id="mac-1") as mac,
        mac.serving(cast(Any, _Responder(_direct_mac_handler(starts, git_actions=git_actions)))),
    ):
        started = rpc.call(
            "coding_job.start_direct",
            {
                "prompt": "Add retry backoff",
                "folder": "~/code/billing",
                "agent": "pi",
                "request_key": "req-git-handoff-1",
            },
        )
        session_id = started["session_id"]
        job_id = started["card"]["id"]

        committed = rpc.call(
            "coding_job.git_action",
            {
                "job_id": job_id,
                "action": "commit",
                "message": "Add webhook retry backoff",
                "request_key": "req-git-commit-1",
            },
        )
        assert committed == {"ok": True, "detail": "Ran commit", "pr_url": None}

        pushed = rpc.call(
            "coding_job.git_action",
            {
                "job_id": job_id,
                "action": "push_pr",
                "request_key": "req-git-push-1",
            },
        )
        assert pushed["ok"] is True
        assert pushed["pr_url"] == "https://github.com/acme/billing/pull/42"

        with pytest.raises(RpcError):
            rpc.call(
                "coding_job.git_action",
                {"job_id": job_id, "action": "commit", "request_key": "req-git-empty-msg"},
            )

        with connect() as conn:
            coding_jobs.observed(
                conn,
                job_id,
                Result(
                    state="done",
                    branch=f"atlas/{job_id}",
                    summary="Implemented exponential backoff in webhook.py.",
                ),
                now=time.time(),
            )

        rpc.call(
            "coding_harness.save",
            {
                "id": "goose",
                "name": "Goose",
                "command": "goose",
                "args": ["acp"],
                "state_dirs": [".config/goose"],
            },
        )
        handed = rpc.call(
            "coding_job.handoff",
            {
                "job_id": job_id,
                "target_agent": "acp:goose",
                "note": "Now add unit tests for 5xx responses.",
                "request_key": "req-handoff-1",
            },
        )
        new_card = handed["card"]
        assert new_card["id"] != job_id
        assert new_card["session_id"] == session_id
        assert new_card["agent"] == "Goose"
        assert len(starts) == 2
        handoff_start = starts[1]
        assert handoff_start["agent"] == "acp"
        assert handoff_start["harness"]["id"] == "goose"
        assert handoff_start["folder"] == "~/code/billing"
        assert handoff_start["starting_ref"] == f"atlas/{job_id}"
        assert "Pi" in handoff_start["prompt"]
        assert "Implemented exponential backoff in webhook.py." in handoff_start["prompt"]
        assert "Now add unit tests for 5xx responses." in handoff_start["prompt"]


def test_start_direct_cloud_computer_fallback(
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write("model_relay: https://atlas.example.com/model-relay/dana/v1\n")

    started = rpc.call(
        "coding_job.start_direct",
        {
            "prompt": "Bootstrap a Python CLI tool",
            "new_repo": True,
            "agent": "pi",
            "place": "cloud_computer",
            "request_key": "req-cloud-direct-1",
        },
    )
    card = started["card"]
    assert card["where"] == "cloud_computer"
    assert card["project"] == "New project"
    assert card["agent"] == "Pi"
    starts = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    assert len(starts) == 1
    assert starts[0]["agent"] == "pi"
    assert starts[0]["job_id"] == card["id"]

    with pytest.raises(RpcError):
        rpc.call(
            "coding_job.git_action",
            {
                "job_id": card["id"],
                "action": "open_editor",
                "request_key": "req-cloud-editor-1",
            },
        )
