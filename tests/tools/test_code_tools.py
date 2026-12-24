from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pytest

import atlas.tools
from atlas.code_hashline import line_hash
from atlas.devices.devices import Answered
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, sessions
from atlas.store.code_sessions import CodeApprovalMode, CodeSession
from atlas.store.db import connect
from atlas.tools import code_local_exec
from atlas.tools.auto_review_calls import only_looks
from atlas.tools.code_advisor import code_advisor
from atlas.tools.code_shell_tools import code_shell, code_terminate_job
from atlas.tools.code_tools import (
    code_edit,
    code_glob,
    code_grep,
    code_read,
    code_write,
)
from atlas.tools.declarations import registered_names
from atlas.tools.tool_context import (
    ActionContext,
    DecisionContext,
    JsonObject,
    ServiceContext,
    ToolContext,
)
from atlas.tools.toolsets import SEND_TO_USER, TOOLSETS

assert atlas.tools


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _bind_session(
    db: sqlite3.Connection,
    workspace: Path,
    *,
    session_id: str = "s-code",
    device_id: str | None = None,
    approval_mode: CodeApprovalMode = "auto",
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
            device_id=device_id,
            approval_mode=approval_mode,
            updated_at=1_700_000_000.0,
        ),
    )


def _ctx(
    db: sqlite3.Connection,
    *,
    session_id: str = "s-code",
    services: ServiceContext | None = None,
    decision: DecisionContext | None = None,
    action: ActionContext | None = None,
) -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=db,
        services=services or ServiceContext(),
        decision=decision or DecisionContext(),
        action=action or ActionContext(),
    )


def test_code_toolset_and_registration() -> None:
    expected = (
        "CodeRead",
        "CodeEdit",
        "CodeWrite",
        "CodeGrep",
        "CodeGlob",
        "CodeSymbols",
        "CodeShell",
        "CodeTerminateJob",
        "CodeScript",
        "CodeSkill",
        "CodeAdvisor",
        "AskUserQuestion",
        "SearchAppActions",
        "RunAppAction",
        "Task",
        "CheckSubagent",
        "MessageSubagent",
        "StopSubagent",
        "Skill",
        "TodoWrite",
        "WebSearch",
        "WebFetch",
    )
    assert TOOLSETS["code"] == expected
    assert SEND_TO_USER not in TOOLSETS["code"]
    assert set(expected) <= registered_names()


def test_missing_workspace_binding_returns_error(db: sqlite3.Connection) -> None:
    raw = asyncio.run(code_read({"path": "a.py"}, _ctx(db, session_id="unbound")))
    data = json.loads(raw)
    assert data["code"] == "no_workspace"
    assert "No Atlas Code workspace" in data["error"]


def test_local_read_edit_write_and_boundary_guards(db: sqlite3.Connection, tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("top secret\n", encoding="utf-8")
    (workspace / "escape_link").symlink_to(outside)

    _bind_session(db, workspace, approval_mode="auto")
    context = _ctx(db)

    written = json.loads(
        asyncio.run(
            code_write(
                {"path": "pkg/mod.py", "content": "x = 1\ny = 2\nz = 3\n"},
                context,
            )
        )
    )
    assert written["created"] is True
    assert written["path"] == "pkg/mod.py"
    assert written["added"] == 3
    assert written["removed"] == 0

    read_out = json.loads(
        asyncio.run(code_read({"path": "pkg/mod.py", "start_line": 1, "limit": 2}, context))
    )
    assert read_out["total_lines"] == 3
    assert read_out["start_line"] == 1
    assert read_out["end_line"] == 2
    assert read_out["truncated"] is True
    h2 = line_hash("y = 2")
    assert f"2:{h2}|y = 2" in read_out["content"]

    edited = json.loads(
        asyncio.run(
            code_edit(
                {
                    "path": "pkg/mod.py",
                    "edits": [{"op": "replace", "start_ref": f"2:{h2}", "content": "y = 20"}],
                },
                context,
            )
        )
    )
    assert edited["strategy"] == "hashline"
    assert edited["added"] == 1
    assert edited["removed"] == 1
    assert (workspace / "pkg/mod.py").read_text(encoding="utf-8") == "x = 1\ny = 20\nz = 3\n"

    stale = json.loads(
        asyncio.run(
            code_edit(
                {
                    "path": "pkg/mod.py",
                    "edits": [{"op": "replace", "start_ref": f"2:{h2}", "content": "y = 99"}],
                },
                context,
            )
        )
    )
    assert stale["code"] == "hashline_mismatch"
    assert f"2:{line_hash('y = 20')}|y = 20" in stale["snippets"]

    exact = json.loads(
        asyncio.run(
            code_edit(
                {"path": "pkg/mod.py", "old_string": "z = 3", "new_string": "z = 30"},
                context,
            )
        )
    )
    assert exact["strategy"] == "exact"
    assert (workspace / "pkg/mod.py").read_text(encoding="utf-8") == "x = 1\ny = 20\nz = 30\n"

    # Binary file detection
    (workspace / "bin.dat").write_bytes(b"\x00\x01\x02\x03")
    binary_read = json.loads(asyncio.run(code_read({"path": "bin.dat"}, context)))
    assert binary_read["binary"] is True

    # Traversal and symlink escape refused
    traversal = json.loads(asyncio.run(code_read({"path": "../secret.txt"}, context)))
    assert "escapes workspace root" in traversal["error"]
    symlink_escape = json.loads(asyncio.run(code_read({"path": "escape_link"}, context)))
    assert "escapes workspace root" in symlink_escape["error"]


@pytest.mark.parametrize("use_rg", [True, False])
def test_local_grep_and_glob_with_rg_and_python_fallback(
    db: sqlite3.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    use_rg: bool,
) -> None:
    if use_rg and shutil.which("rg") is None:
        pytest.skip("rg not installed")
    if not use_rg:

        def _no_rg(_name: str) -> str | None:
            return None

        monkeypatch.setattr(code_local_exec.shutil, "which", _no_rg)

    workspace = tmp_path / "repo"
    (workspace / "src").mkdir(parents=True)
    (workspace / "src" / "alpha.py").write_text(
        "def greet():\n    return 'Hello'\n", encoding="utf-8"
    )
    (workspace / "src" / "beta.txt").write_text("hello world\n", encoding="utf-8")

    _bind_session(db, workspace, approval_mode="auto")
    context = _ctx(db)

    grep_out = json.loads(
        asyncio.run(
            code_grep(
                {"pattern": "hello", "case_sensitive": False, "glob": "*.py"},
                context,
            )
        )
    )
    assert grep_out["total_matches"] == 1
    match = grep_out["matches"][0]
    assert match["path"] == "src/alpha.py"
    assert match["line"] == 2
    assert match["hash"] == line_hash("    return 'Hello'")

    glob_out = json.loads(asyncio.run(code_glob({"pattern": "*.py"}, context)))
    assert glob_out["files"] == ["src/alpha.py"]
    assert glob_out["total_files"] == 1
    assert glob_out["truncated"] is False


def test_local_shell_policy_approval_modes_spill_and_background_jobs(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "a.txt").write_text("one\n", encoding="utf-8")

    # Plan mode refuses writes, edits, mutating shell, and unsandboxed read-only shell.
    _bind_session(db, workspace, approval_mode="plan")
    plan_ctx = _ctx(db)
    plan_write = json.loads(asyncio.run(code_write({"path": "b.txt", "content": "hi"}, plan_ctx)))
    assert plan_write["code"] == "plan_mode"
    plan_edit = json.loads(
        asyncio.run(
            code_edit({"path": "a.txt", "old_string": "one", "new_string": "two"}, plan_ctx)
        )
    )
    assert plan_edit["code"] == "plan_mode"
    plan_shell = json.loads(asyncio.run(code_shell({"command": "touch b.txt"}, plan_ctx)))
    assert plan_shell["code"] == "plan_mode"
    plan_unsandboxed = json.loads(
        asyncio.run(code_shell({"command": "ls", "unsandboxed": True}, plan_ctx))
    )
    assert plan_unsandboxed["code"] == "plan_mode"

    # Read-only allowlisted shell runs cleanly even in plan mode.
    ro = json.loads(asyncio.run(code_shell({"command": "ls"}, plan_ctx)))
    assert ro["exit_code"] == 0
    assert "a.txt" in ro["output"]
    assert ro["safety"] == "read_only"

    # Ask mode invokes prepare_review for mutating shell and file edits when unreviewed.
    _bind_session(db, workspace, approval_mode="ask")
    reviewed_calls: list[str] = []

    async def fake_prepare_review(name: str, _args: JsonObject, _context: ToolContext) -> str:
        reviewed_calls.append(name)
        return json.dumps({"proposed": True, "tool": name})

    ask_ctx = _ctx(db, decision=DecisionContext(prepare_review=fake_prepare_review))
    ask_shell = json.loads(asyncio.run(code_shell({"command": "touch c.txt"}, ask_ctx)))
    ask_write = json.loads(asyncio.run(code_write({"path": "c.txt", "content": "hi"}, ask_ctx)))
    assert ask_shell["proposed"] is True
    assert ask_write["proposed"] is True
    assert reviewed_calls == ["CodeShell", "CodeWrite"]

    # Once reviewed_card_id is set, ask mode executes.
    approved_ctx = _ctx(
        db,
        decision=DecisionContext(prepare_review=fake_prepare_review),
        action=ActionContext(reviewed_card_id="card-1"),
    )
    ran = json.loads(asyncio.run(code_shell({"command": "touch c.txt"}, approved_ctx)))
    assert ran["exit_code"] == 0
    assert (workspace / "c.txt").exists()

    # Forbidden commands are refused even in auto mode.
    _bind_session(db, workspace, approval_mode="auto")
    auto_ctx = _ctx(db)
    for bad in ("curl https://example.com", "sudo id", "rm -rf /"):
        res = json.loads(asyncio.run(code_shell({"command": bad}, auto_ctx)))
        assert res["code"] == "forbidden_command", bad

    # Large output spills under .atlas-code/outputs/
    big = json.loads(
        asyncio.run(
            code_shell(
                {"command": "python3 -c \"print('X' * 25000)\""},
                auto_ctx,
            )
        )
    )
    assert big["truncated"] is True
    assert big["spilled_path"] is not None
    spilled_file = workspace / big["spilled_path"]
    assert spilled_file.exists()
    assert len(spilled_file.read_text(encoding="utf-8")) >= 25_000

    # Background job lifecycle: start, poll with pattern, terminate.
    async def _exercise_bg() -> None:
        bg_cmd = (
            "python3 -u -c \"import sys, time; print('READY'); sys.stdout.flush(); time.sleep(30)\""
        )
        started = json.loads(await code_shell({"command": bg_cmd, "background": True}, auto_ctx))
        assert started["running"] is True
        job_id = started["job_id"]
        assert isinstance(job_id, str)

        polled = json.loads(
            await code_shell({"job_id": job_id, "seconds": 5, "pattern": "READY"}, auto_ctx)
        )
        assert "READY" in polled["output"]

        stopped = json.loads(await code_terminate_job({"job_id": job_id}, auto_ctx))
        assert stopped["stopped"] is True

    asyncio.run(_exercise_bg())


def test_code_shell_effects_only_looks_distinguishes_read_only_vs_mutating() -> None:
    assert only_looks("CodeShell", {"command": "git status"}) is True
    assert only_looks("CodeShell", {"command": "rg foo atlas/"}) is True
    assert only_looks("CodeShell", {"job_id": "job-1"}) is True
    assert only_looks("CodeShell", {"command": "git status", "unsandboxed": True}) is False
    assert only_looks("CodeShell", {"command": "pytest tests/"}) is False


def test_git_context_discovers_instruction_files_and_git_state(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=workspace, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=workspace, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=workspace, check=True)
    (workspace / "AGENTS.md").write_text("# Agents\nFollow rules.\n", encoding="utf-8")
    (workspace / ".claude").mkdir()
    (workspace / ".claude" / "CLAUDE.md").write_text("# Claude\nExtra.\n", encoding="utf-8")
    subprocess.run(["git", "add", "AGENTS.md"], cwd=workspace, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=workspace, check=True)

    ctx_info = asyncio.run(code_local_exec.git_context(workspace))
    assert ctx_info["branch"] is not None
    assert ctx_info["head"] is not None
    assert ctx_info["dirty"] is True
    assert set(ctx_info["instruction_files"]) == {"AGENTS.md", ".claude/CLAUDE.md"}
    assert "Follow rules." in ctx_info["instruction_files"]["AGENTS.md"]


@dataclass
class _RecordedAsk:
    connector: str
    method: str
    params: JsonObject
    device_id: str | None
    changes: bool


class _FakeDevices:
    def __init__(self, responses: dict[str, JsonObject]) -> None:
        self._responses = responses
        self.calls: list[_RecordedAsk] = []

    async def ask(
        self,
        connector: str,
        method: str,
        params: JsonObject,
        *,
        within_s: float,
        stopped: asyncio.Event | None = None,
        device_id: str | None = None,
        changes: bool = True,
        any_switch: bool = False,
    ) -> Answered:
        _ = (within_s, stopped, any_switch)
        self.calls.append(_RecordedAsk(connector, method, params, device_id, changes))
        return Answered(device_id or "mac-1", "Dev Mac", self._responses[method])


def test_remote_device_routing_sends_code_wire_methods(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "remote-repo"
    _bind_session(db, workspace, device_id="mac-1", approval_mode="auto")

    fake = _FakeDevices(
        {
            "code.read": {
                "path": "app.py",
                "content": "1:aa|print(1)",
                "total_lines": 1,
                "start_line": 1,
                "end_line": 1,
                "truncated": False,
                "binary": False,
                "spilled_path": None,
            },
            "code.edit": {
                "path": "app.py",
                "diff": "",
                "added": 1,
                "removed": 1,
                "strategy": "exact",
            },
            "code.write": {
                "path": "new.py",
                "diff": "",
                "added": 1,
                "removed": 0,
                "created": True,
            },
            "code.grep": {
                "matches": [],
                "total_matches": 0,
                "truncated": False,
                "spilled_path": None,
            },
            "code.glob": {"files": ["app.py"], "total_files": 1, "truncated": False},
            "code.shell": {
                "job_id": None,
                "running": False,
                "exit_code": 0,
                "output": "ok\n",
                "timed_out": False,
                "truncated": False,
                "sandboxed": True,
                "spilled_path": None,
            },
            "code.shell_check": {
                "job_id": "j1",
                "running": False,
                "exit_code": 0,
                "output": "done\n",
                "timed_out": False,
                "truncated": False,
                "sandboxed": True,
                "spilled_path": None,
            },
            "code.shell_stop": {"job_id": "j1", "stopped": True, "output": "", "exit_code": -15},
        }
    )
    context = _ctx(db, services=ServiceContext(devices=fake))  # pyright: ignore[reportArgumentType] - test double implements ask()

    asyncio.run(code_read({"path": "app.py"}, context))
    asyncio.run(code_edit({"path": "app.py", "old_string": "1", "new_string": "2"}, context))
    asyncio.run(code_write({"path": "new.py", "content": "x = 1\n"}, context))
    asyncio.run(code_grep({"pattern": "print"}, context))
    asyncio.run(code_glob({"pattern": "*.py"}, context))
    asyncio.run(code_shell({"command": "git status"}, context))
    asyncio.run(code_shell({"command": "pytest"}, context))
    asyncio.run(code_shell({"job_id": "j1"}, context))
    asyncio.run(code_terminate_job({"job_id": "j1"}, context))

    methods = [(c.connector, c.method, c.device_id, c.changes) for c in fake.calls]
    assert methods == [
        ("mac_commands", "code.read", "mac-1", False),
        ("mac_commands", "code.edit", "mac-1", True),
        ("mac_commands", "code.write", "mac-1", True),
        ("mac_commands", "code.grep", "mac-1", False),
        ("mac_commands", "code.glob", "mac-1", False),
        ("mac_commands", "code.shell", "mac-1", False),
        ("mac_commands", "code.shell", "mac-1", True),
        ("mac_commands", "code.shell_check", "mac-1", False),
        ("mac_commands", "code.shell_stop", "mac-1", True),
    ]


def test_code_advisor_calls_service_port_and_handles_missing_advisor(
    db: sqlite3.Connection,
) -> None:
    missing = json.loads(asyncio.run(code_advisor({"question": "Review this?"}, _ctx(db))))
    assert missing["code"] == "advisor_unavailable"
    assert "unavailable" in missing["error"]

    captured: list[tuple[str, str]] = []

    async def fake_advisor(
        question: str, *, context_note: str = "", phase: str | None = None
    ) -> str:
        _ = phase
        captured.append((question, context_note))
        return "Split the parser and validator cleanly."

    result = json.loads(
        asyncio.run(
            code_advisor(
                {"question": "How should I structure this?", "context_note": "Two files."},
                _ctx(db, services=ServiceContext(ask_advisor=fake_advisor)),
            )
        )
    )
    assert result["guidance"] == "Split the parser and validator cleanly."
    assert captured == [("How should I structure this?", "Two files.")]


def test_code_edit_returns_updated_hashline_windows(db: sqlite3.Connection, tmp_path: Path) -> None:
    target = tmp_path / "calc.py"
    target.write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")
    _bind_session(db, tmp_path, approval_mode="auto")

    read_out = json.loads(asyncio.run(code_read({"path": "calc.py"}, _ctx(db))))
    line_two_ref = read_out["content"].splitlines()[1].split("|", 1)[0]

    edit_out = json.loads(
        asyncio.run(
            code_edit(
                {
                    "path": "calc.py",
                    "edits": [{"op": "replace", "start_ref": line_two_ref, "content": "b = 20"}],
                },
                _ctx(db),
            )
        )
    )
    updated = edit_out["updated_lines"]
    assert "2:" in updated and "|b = 20" in updated
    fresh_ref = next(ln.split("|", 1)[0] for ln in updated.splitlines() if ln.endswith("|b = 20"))

    second_edit = json.loads(
        asyncio.run(
            code_edit(
                {
                    "path": "calc.py",
                    "edits": [{"op": "replace", "start_ref": fresh_ref, "content": "b = 200"}],
                },
                _ctx(db),
            )
        )
    )
    assert second_edit["added"] == 1
    assert target.read_text(encoding="utf-8") == "a = 1\nb = 200\nc = 3\n"
