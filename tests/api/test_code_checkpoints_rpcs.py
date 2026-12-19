"""RPC tests for `code_session.checkpoints`, `code_session.restore_checkpoint`, and
`code_session.grant`."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import code_checkpoints, code_sessions
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI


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


def test_restore_checkpoint_errors_for_missing_unbound_or_remote_session(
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
                device_id="remote-mac",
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
    assert remote.value.code == RpcErrorCode.INVALID_PARAMS
    assert "local workspaces" in str(remote.value)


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
