"""Integration tests for worktree-isolated parallel Task subagents in Atlas Code."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from atlas.harness import code_worktree_delegation
from atlas.harness.code_prompt import CodePromptInput, build_code_prompt
from atlas.harness.delegation import Delegations, subagent_tools
from atlas.harness.prompt import Trigger
from atlas.memory.store import MemoryStore
from atlas.pictures import Picture
from atlas.store import code_sessions, tasks
from atlas.store.db import connect
from atlas.store.frozen_prompts import (
    freeze_system_prompt,
    freeze_tool_catalog,
    freeze_tools,
    frozen_tools,
    set_prompt_version,
)
from atlas.store.sessions import Message, add_message, create_session, find_session
from atlas.tools.registry import (
    CatalogContext,
    RunContext,
    SubagentType,
    ToolContext,
    assemble_tools,
    tools_in,
)

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 19, 13, 0, tzinfo=UTC)


def _init_git_repo(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Atlas Dev"], cwd=root, check=True)
    (root / "a.py").write_text("A = 1\n", encoding="utf-8")
    (root / "b.py").write_text("B = 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=root, check=True)


def _branch_exists(root: Path, branch: str) -> bool:
    check = subprocess.run(
        ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"],
        cwd=root,
        check=False,
    )
    return check.returncode == 0


def _path_is_dir(path: Path) -> bool:
    return path.is_dir()


def _path_exists(path: Path) -> bool:
    return path.exists()


def _make_parent_task(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    toolset: str = "code",
    surface: str = "code",
) -> tasks.Task:
    create_session(
        connection,
        session_id,
        source="chat",
        model="gpt-6-luna",
        now=NOW.timestamp(),
        surface=surface,
    )
    msg_id = add_message(
        connection, session_id, Message("user", "Run parallel edits"), now=NOW.timestamp()
    )
    return tasks.begin(
        connection,
        session_id=session_id,
        message_id=msg_id,
        instruction="Run parallel edits",
        trigger="chat",
        toolset=toolset,
        owner="test-owner",
        now=NOW.timestamp(),
    )


def _make_delegations(
    connection: sqlite3.Connection,
    started_calls: list[dict[str, object]],
) -> Delegations:
    def _start(
        session_id: str,
        text: str,
        *,
        trigger: Trigger,
        toolset: str,
        instructions: str,
        model_text: str | None = None,
        parent_id: str,
        delegation_key: str,
        allowed_tools: frozenset[str],
        subagent_type: SubagentType,
        description: str,
        readonly: bool,
        pictures: Sequence[Picture],
    ) -> object:
        del model_text, pictures
        started_calls.append(
            {
                "session_id": session_id,
                "text": text,
                "instructions": instructions,
                "allowed_tools": allowed_tools,
                "subagent_type": subagent_type,
                "description": description,
                "readonly": readonly,
            }
        )
        msg_id = add_message(connection, session_id, Message("user", text), now=NOW.timestamp())
        return tasks.begin(
            connection,
            session_id=session_id,
            message_id=msg_id,
            instruction=text,
            trigger=trigger,
            toolset=toolset,
            owner="test-owner",
            now=NOW.timestamp(),
            parent_id=parent_id,
            delegation_key=delegation_key,
            subagent_type=subagent_type,
            description=description,
            readonly=readonly,
        )

    return Delegations(
        connection,
        _start,
        lambda: NOW.timestamp(),
        lambda _task_id: None,
        lambda _task_id, _text: None,
    )


def _tool_context(
    connection: sqlite3.Connection,
    parent: tasks.Task,
    *,
    call_id: str,
    offered: frozenset[str],
) -> ToolContext:
    return ToolContext(
        session_id=parent.session_id,
        memory=MemoryStore(),
        database=connection,
        clock=lambda: NOW,
        catalog=CatalogContext(offered=offered),
        run_state=RunContext(task=parent, tool_call_id=call_id),
    )


def _finish_child(connection: sqlite3.Connection, child_id: str, result: str) -> None:
    claimed = tasks.claim(connection, child_id, "test-owner", now=NOW.timestamp())
    assert claimed is not None
    assert tasks.finish(connection, claimed, "completed", result=result, now=NOW.timestamp())


async def test_parallel_isolated_worktree_subagents_edit_independently_and_finalize(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "parallel-repo"
    _init_git_repo(repo)
    offered = frozenset(tools_in("code"))

    with closing(connect()) as connection:
        parent = _make_parent_task(connection, "code-parent-1")
        code_sessions.upsert(
            connection,
            code_sessions.CodeSession(
                session_id=parent.session_id,
                workspace_root=str(repo),
                branch="main",
                repo="acme/parallel-repo",
                approval_mode="auto",
                updated_at=NOW.timestamp(),
            ),
        )
        started: list[dict[str, object]] = []
        delegations = _make_delegations(connection, started)
        res_a = json.loads(
            await delegations.invoke(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Update A module",
                    "prompt": "Change A to 2 in a.py",
                    "isolated_worktree": True,
                },
                _tool_context(connection, parent, call_id="call-a", offered=offered),
            )
        )
        res_b = json.loads(
            await delegations.invoke(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Inspect B module",
                    "prompt": "Check b.py without changing files",
                    "isolated_worktree": True,
                },
                _tool_context(connection, parent, call_id="call-b", offered=offered),
            )
        )
        assert "error" not in res_a and "error" not in res_b
        wt_a, wt_b = Path(str(res_a["worktree_path"])), Path(str(res_b["worktree_path"]))
        branch_a, branch_b = str(res_a["worktree_branch"]), str(res_b["worktree_branch"])
        assert wt_a != wt_b and wt_a != repo.resolve() and branch_a != branch_b
        assert _path_is_dir(wt_a) and _path_is_dir(wt_b) and len(started) == 2

        allowed_a = cast(frozenset[str], started[0]["allowed_tools"])
        assert {"CodeRead", "CodeEdit", "CodeWrite", "CodeShell", "CodeScript"} <= allowed_a
        assert "Task" not in allowed_a and branch_a in str(started[0]["instructions"])

        child_a = tasks.find(connection, str(res_a["subagent_id"]))
        child_b = tasks.find(connection, str(res_b["subagent_id"]))
        assert child_a is not None and child_b is not None
        frozen_a = {tool["name"] for tool in frozen_tools(connection, child_a.session_id)}
        assert {"CodeRead", "CodeEdit", "CodeWrite", "CodeShell"} <= frozen_a

        (wt_a / "a.py").write_text("A = 2\n", encoding="utf-8")
        assert (wt_b / "a.py").read_text(encoding="utf-8") == "A = 1\n"
        assert (repo / "a.py").read_text(encoding="utf-8") == "A = 1\n"

        _finish_child(connection, child_a.id, "Updated a.py")
        _finish_child(connection, child_b.id, "Checked b.py")

        checked = json.loads(
            await delegations.invoke(
                "CheckSubagent",
                {},
                _tool_context(connection, parent, call_id="call-check", offered=offered),
            )
        )
        by_id = {entry["subagent_id"]: entry for entry in checked["children"]}

        view_a, view_b = by_id[child_a.id], by_id[child_b.id]
        assert view_a["worktree_path"] == str(wt_a) and view_a["worktree_branch"] == branch_a
        assert view_a["worktree_changed"] is True and view_a["worktree_cleaned"] is False
        assert "a.py" in str(view_a["worktree_summary"])
        assert _path_exists(wt_a) and _branch_exists(repo, branch_a)

        assert view_b["worktree_path"] == str(wt_b) and view_b["worktree_branch"] == branch_b
        assert view_b["worktree_changed"] is False and view_b["worktree_cleaned"] is True
        assert "No changes made" in str(view_b["worktree_summary"])
        assert not _path_exists(wt_b) and not _branch_exists(repo, branch_b)
        assert code_sessions.get(connection, child_b.session_id) is None


async def test_isolated_worktree_refusals(tmp_path: Path) -> None:
    repo = tmp_path / "refusal-repo"
    _init_git_repo(repo)
    offered = frozenset(tools_in("code"))

    with closing(connect()) as connection:
        chat_parent = _make_parent_task(connection, "chat-parent", toolset="chat", surface="chat")
        delegations = _make_delegations(connection, [])
        outside = json.loads(
            await delegations.invoke(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Edit outside code",
                    "prompt": "Do something",
                    "isolated_worktree": True,
                },
                _tool_context(connection, chat_parent, call_id="call-1", offered=offered),
            )
        )
        assert "only available inside an Atlas Code session" in outside["error"]

        remote_parent = _make_parent_task(connection, "code-remote")
        code_sessions.upsert(
            connection,
            code_sessions.CodeSession(
                session_id=remote_parent.session_id,
                workspace_root="/remote/repo",
                device_id="mac-123",
                branch="main",
                repo="acme/remote",
                approval_mode="auto",
                updated_at=NOW.timestamp(),
            ),
        )
        remote = json.loads(
            await delegations.invoke(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Remote edit",
                    "prompt": "Edit remote",
                    "isolated_worktree": True,
                },
                _tool_context(connection, remote_parent, call_id="call-2", offered=offered),
            )
        )
        assert "local repository workspaces" in remote["error"]

        local_parent = _make_parent_task(connection, "code-local")
        code_sessions.upsert(
            connection,
            code_sessions.CodeSession(
                session_id=local_parent.session_id,
                workspace_root=str(repo),
                branch="main",
                repo="acme/local",
                approval_mode="auto",
                updated_at=NOW.timestamp(),
            ),
        )
        prepared_ro = await code_worktree_delegation.prepare_code_child(
            connection,
            code_worktree_delegation.CodeChildRequest(
                parent=local_parent,
                child_session_id="ro-child-session",
                subagent_type="executor",
                description="Readonly check",
                readonly=True,
                isolated_worktree=True,
                resumed=None,
                permitted=offered,
                instructions="Read files",
                now=NOW.timestamp(),
            ),
        )
        assert prepared_ro.error is not None
        assert "readonly Subagents do not modify files" in prepared_ro.error

        readonly_tools = subagent_tools(
            connection, "executor", readonly=True, parent=local_parent, offered=offered
        )
        assert readonly_tools == frozenset(
            {"CodeRead", "CodeGrep", "CodeGlob", "CodeSkill", "WebSearch"}
        )


def test_code_prompt_mentions_isolated_worktree_when_task_is_offered() -> None:
    with_task = build_code_prompt(
        CodePromptInput(started_at=NOW, zone=None, tool_names=("CodeRead", "Task"))
    )
    without_task = build_code_prompt(
        CodePromptInput(started_at=NOW, zone=None, tool_names=("CodeRead",))
    )

    assert "isolated_worktree: true" in with_task
    assert "isolated_worktree: true" not in without_task


async def test_code_subagent_inherits_parent_model_override_when_parent_session_default_differs(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "override-repo"
    _init_git_repo(repo)
    offered = frozenset(tools_in("code"))

    with closing(connect()) as connection:
        create_session(
            connection,
            "code-override-parent",
            source="chat",
            model="deepseek-flash",
            now=NOW.timestamp(),
            surface="code",
        )
        tools, catalog = assemble_tools("code", users_own=True)
        freeze_system_prompt(connection, "code-override-parent", "FROZEN PROMPT")
        freeze_tools(connection, "code-override-parent", tools)
        freeze_tool_catalog(connection, "code-override-parent", catalog)
        set_prompt_version(connection, "code-override-parent", "v-override-test")
        msg_id = add_message(
            connection,
            "code-override-parent",
            Message("user", "Delegate work"),
            now=NOW.timestamp(),
        )
        parent = tasks.begin(
            connection,
            session_id="code-override-parent",
            message_id=msg_id,
            instruction="Delegate work",
            trigger="chat",
            toolset="code",
            owner="test-owner",
            now=NOW.timestamp(),
        )
        code_sessions.upsert(
            connection,
            code_sessions.CodeSession(
                session_id=parent.session_id,
                workspace_root=str(repo),
                branch="main",
                repo="acme/override-repo",
                approval_mode="auto",
                model_override="gpt-6-luna",
                updated_at=NOW.timestamp(),
            ),
        )
        started: list[dict[str, object]] = []
        delegations = _make_delegations(connection, started)
        exec_res = json.loads(
            await delegations.invoke(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Isolated edit",
                    "prompt": "Update a.py",
                    "isolated_worktree": True,
                },
                _tool_context(connection, parent, call_id="call-exec", offered=offered),
            )
        )
        clone_res = json.loads(
            await delegations.invoke(
                "Task",
                {
                    "subagent_type": "clone",
                    "description": "Clone check",
                    "prompt": "Review b.py",
                },
                _tool_context(connection, parent, call_id="call-clone", offered=offered),
            )
        )
        assert "error" not in exec_res and "error" not in clone_res

        exec_child = tasks.find(connection, str(exec_res["subagent_id"]))
        clone_child = tasks.find(connection, str(clone_res["subagent_id"]))
        assert exec_child is not None and clone_child is not None

        exec_session = find_session(connection, exec_child.session_id)
        clone_session = find_session(connection, clone_child.session_id)
        assert exec_session is not None and exec_session.model == "gpt-6-luna"
        assert clone_session is not None and clone_session.model == "gpt-6-luna"

        exec_code = code_sessions.get(connection, exec_child.session_id)
        clone_code = code_sessions.get(connection, clone_child.session_id)
        assert exec_code is not None and exec_code.model_override == "gpt-6-luna"
        assert clone_code is not None and clone_code.model_override == "gpt-6-luna"

        _finish_child(connection, exec_child.id, "Done")
        await delegations.invoke(
            "CheckSubagent",
            {"subagent_id": exec_child.id},
            _tool_context(connection, parent, call_id="call-clean", offered=offered),
        )
