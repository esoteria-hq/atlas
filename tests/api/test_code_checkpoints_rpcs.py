"""RPC tests for `code_session.checkpoints`, `code_session.restore_checkpoint`, and
`code_session.grant`."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import code_checkpoints, code_sessions
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI


class _DeviceResponder:
    def __init__(self, handler: Any) -> None:
        self._handler = handler

    def answer(self, frame: dict[str, Any]) -> dict[str, Any]:
        result = self._handler(frame["method"], frame["params"])
        return {"type": "answer", "id": frame["id"], "result": result}


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        shell=False,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _make_repo(folder: Path) -> Path:
    folder.mkdir(parents=True)
    _git(folder, "init", "-q", "-b", "main")
    _git(folder, "config", "user.email", "dev@example.com")
    _git(folder, "config", "user.name", "Dev")
    (folder / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-q", "-m", "initial")
    return folder.resolve()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return _make_repo(tmp_path / "project")


def test_checkpoints_captured_on_turn_and_restored_via_rpc(
    rpc: Rpc, repo: Path, fake_openai: FakeOpenAI
) -> None:
    session_id = rpc.call(
        "code_session.create", {"workspace_root": str(repo), "approval_mode": "ask"}
    )["session"]["session_id"]

    assert rpc.call("code_session.checkpoints", {"session_id": session_id}) == {"checkpoints": []}

    fake_openai.reply("Checked the file.")
    rpc.submit(session_id, "Update app.py to version 2")

    listed = rpc.call("code_session.checkpoints", {"session_id": session_id})["checkpoints"]
    assert len(listed) == 1
    first = listed[0]
    assert first["session_id"] == session_id
    assert first["turn_index"] == 1
    assert len(first["tree_sha"]) == 40
    assert first["label"] == "Update app.py to version 2"

    (repo / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    (repo / "extra.py").write_text("EXTRA = True\n", encoding="utf-8")

    fake_openai.reply("Second turn done.")
    rpc.submit(session_id, "Review changes")

    listed_two = rpc.call("code_session.checkpoints", {"session_id": session_id})["checkpoints"]
    assert [item["turn_index"] for item in listed_two] == [2, 1]
    limited = rpc.call("code_session.checkpoints", {"session_id": session_id, "limit": 1})[
        "checkpoints"
    ]
    assert [item["checkpoint_id"] for item in limited] == [listed_two[0]["checkpoint_id"]]

    restored = rpc.call(
        "code_session.restore_checkpoint",
        {"session_id": session_id, "checkpoint_id": first["checkpoint_id"]},
    )
    assert restored["restored"] is True
    assert restored["checkpoint_id"] == first["checkpoint_id"]
    assert restored["tree_sha"] == first["tree_sha"]
    assert first["tree_sha"][:12] in restored["summary"]
    assert (repo / "app.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert not (repo / "extra.py").exists()


def test_plan_mode_skips_automatic_turn_checkpoints(
    rpc: Rpc, repo: Path, fake_openai: FakeOpenAI
) -> None:
    session_id = rpc.call(
        "code_session.create", {"workspace_root": str(repo), "approval_mode": "plan"}
    )["session"]["session_id"]

    fake_openai.reply("Here is the plan.")
    rpc.submit(session_id, "Plan the migration")

    assert rpc.call("code_session.checkpoints", {"session_id": session_id}) == {"checkpoints": []}


def test_restore_checkpoint_errors_for_missing_unbound_or_offline_remote_session(
    rpc: Rpc, repo: Path
) -> None:
    session_id = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"][
        "session_id"
    ]

    with pytest.raises(RpcError) as missing:
        rpc.call(
            "code_session.restore_checkpoint",
            {"session_id": session_id, "checkpoint_id": "no-such-checkpoint"},
        )
    assert missing.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as unbound:
        rpc.call("code_session.checkpoints", {"session_id": "unbound-chat"})
    assert unbound.value.code == RpcErrorCode.SESSION_NOT_FOUND

    with connect() as db:
        bound = code_sessions.get(db, session_id)
        assert bound is not None
        code_sessions.upsert(
            db,
            code_sessions.CodeSession(
                session_id=bound.session_id,
                workspace_root=bound.workspace_root,
                device_id="offline-remote-mac",
                branch=bound.branch,
                repo=bound.repo,
                approval_mode=bound.approval_mode,
                updated_at=bound.updated_at,
            ),
        )
        ckpt = code_checkpoints.record(
            db,
            session_id,
            code_checkpoints.NewCheckpoint(turn_index=1, tree_sha="a" * 40, label="remote"),
            now=1.0,
        )

    with pytest.raises(RpcError) as remote:
        rpc.call(
            "code_session.restore_checkpoint",
            {"session_id": session_id, "checkpoint_id": ckpt.checkpoint_id},
        )
    assert remote.value.code == RpcErrorCode.NOTHING_CHANGED


def _remote_device_handler(
    seen: list[tuple[str, dict[str, Any]]],
) -> Callable[[str, dict[str, Any]], dict[str, Any]]:
    def _handle(method: str, params: dict[str, Any]) -> dict[str, Any]:
        seen.append((method, dict(params)))
        if method == "code.git_context":
            return {
                "root": params["workspace"],
                "branch": "remote-main",
                "head": "deadbee",
                "dirty": False,
                "status_summary": "",
                "instruction_files": {},
            }
        if method == "code.checkpoint_restore":
            return {"summary": f"Restored workspace to tree {params['tree_sha'][:12]}."}
        if method == "coding.check":
            cmds = params.get("commands", [])
            return {"installed": {cmd: cmd == "pi" for cmd in cmds}}
        raise AssertionError(f"unexpected method {method}")

    return _handle


def _seed_external_session(session_id: str) -> None:
    with connect() as db:
        bound = code_sessions.get(db, session_id)
        assert bound is not None
        code_sessions.upsert(
            db,
            code_sessions.CodeSession(
                session_id=bound.session_id,
                workspace_root=bound.workspace_root,
                device_id=bound.device_id,
                branch=bound.branch,
                repo=bound.repo,
                approval_mode=bound.approval_mode,
                updated_at=bound.updated_at,
                external_session_id="ext-123",
            ),
        )


def test_remote_checkpoint_restore_device_switch_and_remote_harnesses_rpc(
    client: TestClient, rpc: Rpc, repo: Path
) -> None:
    seen: list[tuple[str, dict[str, Any]]] = []
    tree_sha = "b" * 40
    created = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"]
    session_id = created["session_id"]
    assert created["device_id"] is None
    assert created["device_name"] == ""
    _seed_external_session(session_id)

    with (
        mac_on_the_line(
            client,
            "mac_commands",
            device_id="gpu-node-1",
            name="GPU Workstation",
            platform="linux",
        ) as mac,
        mac.serving(cast(Any, _DeviceResponder(_remote_device_handler(seen)))),
    ):
        switched = rpc.call(
            "code_session.update",
            {
                "session_id": session_id,
                "device_id": "gpu-node-1",
                "workspace_root": "/srv/work/ml-repo",
            },
        )["session"]
        assert switched["device_id"] == "gpu-node-1"
        assert switched["device_name"] == "GPU Workstation"
        assert switched["workspace_root"] == "/srv/work/ml-repo"
        assert switched["branch"] == "remote-main"
        assert switched["repo"] == "ml-repo"
        assert switched["external_session_id"] is None

        with connect() as db:
            ckpt = code_checkpoints.record(
                db,
                session_id,
                code_checkpoints.NewCheckpoint(turn_index=1, tree_sha=tree_sha, label="remote"),
                now=2.0,
            )
        restored = rpc.call(
            "code_session.restore_checkpoint",
            {"session_id": session_id, "checkpoint_id": ckpt.checkpoint_id},
        )
        assert restored == {
            "restored": True,
            "checkpoint_id": ckpt.checkpoint_id,
            "tree_sha": tree_sha,
            "summary": f"Restored workspace to tree {tree_sha[:12]}.",
        }

        harnesses = rpc.call("code_session.harnesses", {"session_id": session_id})["harnesses"]
        atlas_entry = next(h for h in harnesses if h["id"] == "atlas")
        assert atlas_entry["installed"] is True
        assert "Atlas Code" in atlas_entry["description"]
        pi_entry = next((h for h in harnesses if h["command"] == "pi"), None)
        if pi_entry is not None:
            assert pi_entry["installed"] is True

        back_local = rpc.call(
            "code_session.update",
            {
                "session_id": session_id,
                "clear_device_id": True,
                "workspace_root": str(repo),
            },
        )["session"]
        assert back_local["device_id"] is None
        assert back_local["device_name"] == ""
        assert back_local["workspace_root"] == str(repo)

    called_methods = [m for m, _ in seen]
    assert {"code.git_context", "code.checkpoint_restore", "coding.check"} <= set(called_methods)


def test_grant_rpc_persists_session_allow_rules(rpc: Rpc, repo: Path) -> None:
    session_id = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"][
        "session_id"
    ]

    tool_result = rpc.call(
        "code_session.grant",
        {"session_id": session_id, "scope": "tool", "pattern": "CodeWrite"},
    )
    assert tool_result == {
        "granted": True,
        "session_id": session_id,
        "scope": "tool",
        "pattern": "CodeWrite",
    }

    shell_result = rpc.call(
        "code_session.grant",
        {"session_id": session_id, "scope": "shell_prefix", "pattern": "pytest"},
    )
    assert shell_result == {
        "granted": True,
        "session_id": session_id,
        "scope": "shell_prefix",
        "pattern": "pytest",
    }

    deny_result = rpc.call(
        "code_session.grant",
        {"session_id": session_id, "scope": "unsandboxed_denied", "pattern": "turn-1"},
    )
    assert deny_result == {
        "granted": True,
        "session_id": session_id,
        "scope": "unsandboxed_denied",
        "pattern": "turn-1",
    }

    with connect() as db:
        assert code_sessions.has_session_allow(db, session_id, "tool", "CodeWrite") is True
        assert code_sessions.has_session_allow(db, session_id, "shell_cmd", "pytest") is True
        assert code_sessions.has_session_allow(db, session_id, "deny_unsandboxed", "turn-1") is True
        assert code_sessions.has_session_allow(db, session_id, "tool", "CodeShell") is False

    with pytest.raises(RpcError) as blank:
        rpc.call(
            "code_session.grant",
            {"session_id": session_id, "scope": "tool", "pattern": "   "},
        )
    assert blank.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as unbound:
        rpc.call(
            "code_session.grant",
            {"session_id": "unbound-chat", "scope": "tool", "pattern": "CodeWrite"},
        )
    assert unbound.value.code == RpcErrorCode.SESSION_NOT_FOUND
