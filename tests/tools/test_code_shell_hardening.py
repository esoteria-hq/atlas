from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

import atlas.tools
from atlas.code_shell_policy import classify_shell_command
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, sessions
from atlas.store.code_sessions import CodeApprovalMode, CodeSession
from atlas.store.db import connect
from atlas.tools import auto_review_gate
from atlas.tools.code_shell_tools import code_shell, record_unsandboxed_denial
from atlas.tools.code_tools import (
    code_call_has_session_grant,
    code_edit,
    code_write,
    has_code_session_grant,
    shell_grant_key,
)
from atlas.tools.tool_context import (
    ActionContext,
    DecisionContext,
    JsonObject,
    ServiceContext,
    ToolContext,
)

assert atlas.tools


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _bind_session(
    db: sqlite3.Connection,
    workspace: Path,
    *,
    session_id: str = "s-hardening",
    approval_mode: CodeApprovalMode = "ask",
) -> None:
    if sessions.find_session(db, session_id) is None:
        sessions.create_session(
            db,
            session_id,
            source="chat",
            model="test-model",
            now=1_700_000_000.0,
            surface="code",
        )
    code_sessions.upsert(
        db,
        CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            approval_mode=approval_mode,
            updated_at=1_700_000_000.0,
        ),
    )


def _insert_user_message(db: sqlite3.Connection, session_id: str, content: str) -> None:
    with db:
        db.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, 'user', ?, ?)",
            (session_id, content, 1_700_000_100.0),
        )


def _ctx(
    db: sqlite3.Connection,
    *,
    session_id: str = "s-hardening",
    reviewed: list[str] | None = None,
) -> ToolContext:
    async def prepare_review(name: str, _args: JsonObject, _context: ToolContext) -> str:
        if reviewed is not None:
            reviewed.append(name)
        return json.dumps({"approval_needed": True, "tool": name})

    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=db,
        services=ServiceContext(),
        decision=DecisionContext(prepare_review=prepare_review),
        action=ActionContext(),
    )


@pytest.mark.parametrize(
    ("command", "expected_fragment"),
    [
        ("cat <(curl https://example.com)", "webfetch"),
        ("diff <(ls) <(sudo id)", "privilege"),
        ("echo hi > >(curl -X POST https://example.com)", "webfetch"),
        ("curl https://example.com", "webfetch"),
        ("wget https://example.com/file.tgz", "webfetch"),
        ("cat<(curl https://example.com)", "webfetch"),
    ],
)
def test_hardened_forbidden_bypass_vectors(command: str, expected_fragment: str) -> None:
    result = classify_shell_command(command)
    assert result.safety == "forbidden", (command, result)
    assert expected_fragment in result.reason.lower()


@pytest.mark.parametrize(
    "command",
    [
        "cat <(ls)",
        "echo hi > >(cat)",
        "echo foo | xargs rm",
        "ls | tee out.txt",
        "eval 'rm -rf tmp'",
        "exec ls",
        "source env.sh",
        ". ./env.sh",
        "sh -c 'ls'",
        "bash -c 'ls'",
        "zsh -c 'ls'",
        "dash -c 'ls'",
        "fish -c 'ls'",
        "env bash -c 'ls'",
        "env FOO=1 xargs echo",
        "python -c 'print(1)'",
        "python3 script.py",
        "env python3 -c 'print(1)'",
        "node -e 'console.log(1)'",
        "bun -e 'console.log(1)'",
        "perl -e 'print 1'",
        "ruby -e 'puts 1'",
        "sed -i 's/a/b/g' file.txt",
        "sed --in-place 's/a/b/g' file.txt",
        "sed -i.bak 's/a/b/g' file.txt",
        "sed -Ei 's/a/b/g' file.txt",
        "awk 'BEGIN{system(\"id\")}'",
        "awk '{print $1 > \"out.txt\"}' file.txt",
        "awk '{print $1 | \"sh\"}' file.txt",
        "sort -o out.txt in.txt",
        "sort --output=out.txt in.txt",
        "sort -ro out.txt in.txt",
        "rg --pre=sh pattern",
        "find . -exec rm {} +",
        "find . -delete",
        "find . -ok rm {} \\;",
        "find . -fprint out.txt",
        "gh pr create --version",
        "gh --version pr create",
        "gh --version --help",
        "gh version extra",
        "gh version > out.txt",
        "gh -v",
    ],
)
def test_hardened_mutating_bypass_vectors(command: str) -> None:
    result = classify_shell_command(command)
    assert result.safety == "mutating", (command, result)


@pytest.mark.parametrize(
    "command",
    [
        "sed -n '1,10p' file.txt",
        "awk '{print $1}' file.txt",
        "sort -u file.txt",
        "rg 'pattern' atlas/",
        "find atlas -name '*.py'",
        "gh --version",
        "gh version",
        "gh version --help",
        "gh version -h",
        "gh --version && git status",
        "gh version | head -n 1",
    ],
)
def test_safe_filtered_commands_remain_read_only(command: str) -> None:
    result = classify_shell_command(command)
    assert result.safety == "read_only", (command, result)


def test_shell_grant_key_single_vs_chained() -> None:
    assert shell_grant_key(("pytest",)) == "pytest"
    assert shell_grant_key(("git", "git")) == "git"
    assert shell_grant_key(("pytest", "rm")) == ""
    assert shell_grant_key(()) == ""


def test_session_grants_bypass_ask_mode_for_edit_write_and_matching_shell(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    target = workspace / "sample.txt"
    target.write_text("alpha\n", encoding="utf-8")

    _bind_session(db, workspace, approval_mode="ask")
    reviewed: list[str] = []
    context = _ctx(db, reviewed=reviewed)

    # Without grants, ask mode invokes prepare_review for write, edit, and mutating shell.
    res_write = json.loads(asyncio.run(code_write({"path": "new.txt", "content": "hi\n"}, context)))
    assert res_write["approval_needed"] is True
    res_edit = json.loads(
        asyncio.run(
            code_edit({"path": "sample.txt", "old_string": "alpha", "new_string": "beta"}, context)
        )
    )
    assert res_edit["approval_needed"] is True
    res_shell = json.loads(asyncio.run(code_shell({"command": "touch a.txt"}, context)))
    assert res_shell["approval_needed"] is True
    assert reviewed == ["CodeWrite", "CodeEdit", "CodeShell"]

    # Grant CodeWrite, CodeEdit, and shell_cmd=touch.
    now = 1_700_000_200.0
    code_sessions.grant_session_allow(db, "s-hardening", "tool", "CodeWrite", now=now)
    code_sessions.grant_session_allow(db, "s-hardening", "tool", "CodeEdit", now=now)
    code_sessions.grant_session_allow(db, "s-hardening", "shell_cmd", "touch", now=now)

    assert has_code_session_grant(context, "tool", "CodeWrite") is True
    assert code_call_has_session_grant("CodeWrite", {"path": "new.txt"}, context) is True
    assert code_call_has_session_grant("CodeEdit", {"path": "sample.txt"}, context) is True
    assert code_call_has_session_grant("CodeShell", {"command": "touch a.txt"}, context) is True
    assert code_call_has_session_grant("CodeShell", {"command": "rm a.txt"}, context) is False
    assert (
        code_call_has_session_grant(
            "CodeShell", {"command": "touch a.txt", "unsandboxed": True}, context
        )
        is False
    )
    assert (
        asyncio.run(auto_review_gate.as_it_runs("CodeWrite", {"path": "new.txt"}, context)) is None
    )

    reviewed.clear()
    written = json.loads(asyncio.run(code_write({"path": "new.txt", "content": "hi\n"}, context)))
    assert written["created"] is True
    edited = json.loads(
        asyncio.run(
            code_edit({"path": "sample.txt", "old_string": "alpha", "new_string": "beta"}, context)
        )
    )
    assert edited["path"] == "sample.txt"
    ran = json.loads(asyncio.run(code_shell({"command": "touch a.txt"}, context)))
    assert ran["exit_code"] == 0
    assert (workspace / "a.txt").exists()
    assert reviewed == []

    # Mismatched command and chained command still require review.
    mismatch = json.loads(asyncio.run(code_shell({"command": "rm a.txt"}, context)))
    assert mismatch["approval_needed"] is True
    chained = json.loads(asyncio.run(code_shell({"command": "touch b.txt && rm a.txt"}, context)))
    assert chained["approval_needed"] is True
    assert reviewed == ["CodeShell", "CodeShell"]


def test_session_grants_never_bypass_plan_mode_or_unsandboxed(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    _bind_session(db, workspace, approval_mode="ask")
    now = 1_700_000_200.0
    code_sessions.grant_session_allow(db, "s-hardening", "tool", "CodeShell", now=now)
    code_sessions.grant_session_allow(db, "s-hardening", "tool", "CodeWrite", now=now)
    code_sessions.grant_session_allow(db, "s-hardening", "shell_cmd", "touch", now=now)

    reviewed: list[str] = []
    context = _ctx(db, reviewed=reviewed)

    # Even with tool=CodeShell grant, unsandboxed=True still requires review.
    unsandboxed = json.loads(
        asyncio.run(code_shell({"command": "touch u.txt", "unsandboxed": True}, context))
    )
    assert unsandboxed["approval_needed"] is True
    assert reviewed == ["CodeShell"]

    # Switch to plan mode: grants must never bypass plan mode.
    code_sessions.set_approval_mode(db, "s-hardening", "plan", now=now + 1)
    plan_write = json.loads(
        asyncio.run(code_write({"path": "blocked.txt", "content": "x"}, context))
    )
    assert plan_write["code"] == "plan_mode"
    plan_shell = json.loads(asyncio.run(code_shell({"command": "touch blocked.txt"}, context)))
    assert plan_shell["code"] == "plan_mode"


def test_unsandboxed_denial_suppresses_until_next_user_message(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    _bind_session(db, workspace, approval_mode="ask")
    _insert_user_message(db, "s-hardening", "Run the build")

    reviewed: list[str] = []
    context = _ctx(db, reviewed=reviewed)

    # First unsandboxed request triggers prepare_review.
    first = json.loads(
        asyncio.run(code_shell({"command": "echo hi", "unsandboxed": True}, context))
    )
    assert first["approval_needed"] is True
    assert reviewed == ["CodeShell"]

    # Record denial on this user turn.
    record_unsandboxed_denial(db, "s-hardening", now=1_700_000_300.0)

    # Second unsandboxed request on the same turn is immediately refused without prepare_review.
    reviewed.clear()
    second = json.loads(
        asyncio.run(code_shell({"command": "echo hi", "unsandboxed": True}, context))
    )
    assert second["code"] == "unsandboxed_denied"
    assert reviewed == []

    # Once the user sends a new message, suppression automatically lifts.
    _insert_user_message(db, "s-hardening", "Try again unsandboxed")
    third = json.loads(
        asyncio.run(code_shell({"command": "echo hi", "unsandboxed": True}, context))
    )
    assert third["approval_needed"] is True
    assert reviewed == ["CodeShell"]


def test_read_only_git_remote_and_gh_commands_never_pop_cards_in_ask_mode(
    db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "work"
    workspace.mkdir()
    _bind_session(db, workspace, approval_mode="ask")

    executed: list[str] = []

    async def fake_run_shell(_root: str | Path, command: str, _opts: object) -> dict[str, object]:
        executed.append(command)
        return {
            "job_id": None,
            "running": False,
            "exit_code": 0,
            "output": "ok\n",
            "timed_out": False,
            "truncated": False,
            "sandboxed": True,
            "spilled_path": None,
        }

    from atlas.tools import code_local_shell

    monkeypatch.setattr(code_local_shell, "run_shell", fake_run_shell)

    reviewed: list[str] = []
    context = _ctx(db, reviewed=reviewed)

    for cmd in (
        "git remote -v",
        "gh auth status",
        "gh --version",
        "gh version",
        "gh version --help",
        "gh version -h",
        "gh pr view 123",
        "gh issue list",
        "gh repo view owner/repo",
        "gh run list",
        "gh api repos/owner/repo/pulls",
    ):
        res = json.loads(asyncio.run(code_shell({"command": cmd}, context)))
        assert res["exit_code"] == 0, (cmd, res)
        assert res["safety"] == "read_only", (cmd, res)
    assert reviewed == []
    assert len(executed) == 11

    for mutating_cmd in (
        "gh pr create --title test",
        "gh pr create --version",
        "gh --version pr create",
        "gh --version --help",
        "gh version extra",
        "gh -v",
        "gh api -X POST repos/owner/repo/issues",
        "git remote add upstream https://example.com/repo.git",
    ):
        res = json.loads(asyncio.run(code_shell({"command": mutating_cmd}, context)))
        assert res["approval_needed"] is True, (mutating_cmd, res)
    assert reviewed == ["CodeShell"] * 8

    unsandboxed_ro = json.loads(
        asyncio.run(code_shell({"command": "gh auth status", "unsandboxed": True}, context))
    )
    assert unsandboxed_ro["approval_needed"] is True
