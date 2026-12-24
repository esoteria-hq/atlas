"""Atlas Code session RPCs (`code_session.*`): create (new or binding an existing chat), get, list,
update, detach, the chat list's workspace badges, and `prompt.submit` running a bound session with
the Atlas Code toolset while a regular chat keeps the chat toolset."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas import config_coding_agents
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.coding_agent_kinds import AcpHarness
from atlas.harness.agent import Agent
from atlas.store import code_program_sessions
from atlas.store.code_program_sessions import ProgramSession
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


def _repo(folder: Path, branch: str = "main") -> Path:
    folder.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", branch], cwd=folder, check=True, shell=False)
    return folder.resolve()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return _repo(tmp_path / "project")


@pytest.fixture
def toolsets(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
    """The (toolset, surface) of every run the engine starts, in order."""
    seen: list[tuple[str, str | None]] = []
    original = Agent.run

    def recording(self: Agent, *args: Any, **kwargs: Any) -> Any:
        seen.append((kwargs["toolset"], kwargs.get("surface")))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Agent, "run", recording)
    return seen


def test_create_a_new_session_and_read_it_back(rpc: Rpc, repo: Path) -> None:
    created = rpc.call(
        "code_session.create",
        {"workspace_root": str(repo), "approval_mode": "auto", "step_budget": 40},
    )

    session = created["session"]
    assert created["epoch"]
    assert session["workspace_root"] == str(repo)
    assert session["device_id"] is None
    assert (session["branch"], session["repo"]) == ("main", "project")
    assert (session["approval_mode"], session["step_budget"]) == ("auto", 40)
    assert rpc.call("code_session.get", {"session_id": session["session_id"]}) == {
        "session": session
    }
    listed = rpc.call("code_session.list")["sessions"]
    assert [each["session_id"] for each in listed] == [session["session_id"]]


def test_create_refuses_a_missing_workspace_or_session(rpc: Rpc, tmp_path: Path) -> None:
    with pytest.raises(RpcError) as missing:
        rpc.call("code_session.create", {"workspace_root": str(tmp_path / "nowhere")})
    assert missing.value.code == RpcErrorCode.INVALID_PARAMS
    assert rpc.call("code_session.list")["sessions"] == []

    with pytest.raises(RpcError) as unknown:
        rpc.call(
            "code_session.create", {"workspace_root": str(tmp_path), "session_id": "no-such-chat"}
        )
    assert unknown.value.code == RpcErrorCode.SESSION_NOT_FOUND


def test_bind_an_existing_chat_keeps_its_title_and_history(
    rpc: Rpc, repo: Path, fake_openai: FakeOpenAI
) -> None:
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Sure.")
    rpc.submit(chat, "Plan the refactor")
    assert rpc.call("code_session.get", {"session_id": chat}) == {"session": None}

    bound = rpc.call("code_session.create", {"workspace_root": str(repo), "session_id": chat})

    assert bound["session"]["session_id"] == chat
    assert bound["session"]["last_activity_at"] is not None
    history = rpc.call("session.history", {"session_id": chat})
    assert len(history["messages"]) == 2


def test_update_settings_mid_session(rpc: Rpc, repo: Path, tmp_path: Path) -> None:
    session_id = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"][
        "session_id"
    ]

    def update(**changes: object) -> Json:
        return rpc.call("code_session.update", {"session_id": session_id, **changes})["session"]

    changed = update(
        approval_mode="plan",
        model_override="gpt-x",
        advisor_model="reviewer-1",
        advisor_effort="max",
        effort_override="low",
    )
    assert (
        changed["approval_mode"],
        changed["model_override"],
        changed["advisor_model"],
        changed["advisor_effort"],
        changed["effort_override"],
    ) == (
        "plan",
        "gpt-x",
        "reviewer-1",
        "max",
        "low",
    )
    assert changed["suggested_advisor_model"]
    kept = update(step_budget=12)
    assert (
        kept["model_override"],
        kept["advisor_model"],
        kept["advisor_effort"],
        kept["effort_override"],
        kept["step_budget"],
    ) == (
        "gpt-x",
        "reviewer-1",
        "max",
        "low",
        12,
    )
    cleared = update(
        clear_model_override=True,
        clear_advisor_model=True,
        clear_advisor_effort=True,
        clear_effort_override=True,
    )
    assert (
        cleared["model_override"],
        cleared["advisor_model"],
        cleared["advisor_effort"],
        cleared["effort_override"],
    ) == (
        None,
        None,
        None,
        None,
    )
    assert cleared["approval_mode"] == "plan"

    other = _repo(tmp_path / "other", branch="develop")
    moved = update(workspace_root=str(other))
    assert (moved["workspace_root"], moved["branch"], moved["repo"]) == (
        str(other),
        "develop",
        "other",
    )
    assert rpc.call("code_session.get", {"session_id": session_id})["session"] == moved

    with pytest.raises(RpcError) as unbound:
        rpc.call("code_session.update", {"session_id": "plain-chat", "approval_mode": "auto"})
    assert unbound.value.code == RpcErrorCode.SESSION_NOT_FOUND


def test_detach_removes_only_the_binding(rpc: Rpc, repo: Path) -> None:
    session_id = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"][
        "session_id"
    ]

    assert rpc.call("code_session.detach", {"session_id": session_id}) == {"detached": True}
    assert rpc.call("code_session.get", {"session_id": session_id}) == {"session": None}
    assert rpc.call("code_session.detach", {"session_id": session_id}) == {"detached": False}
    assert rpc.call("code_session.list")["sessions"] == []


def test_a_bound_session_runs_with_the_code_toolset_and_shows_its_workspace(
    rpc: Rpc,
    repo: Path,
    fake_openai: FakeOpenAI,
    toolsets: list[tuple[str, str | None]],
) -> None:
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Chat answer.")
    rpc.submit(chat, "Hello")
    coding = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"]["session_id"]
    fake_openai.reply("Code answer.")
    rpc.submit(coding, "Read the repo")

    assert toolsets == [("chat", None), ("code", "code")]
    listed = {each["id"]: each for each in rpc.call("session.list")["sessions"]}
    assert listed[chat]["code"] is None
    assert listed[coding]["code"] == {"workspace": str(repo), "branch": "main", "teammate": None}

    rpc.call("code_session.detach", {"session_id": coding})
    fake_openai.reply("Back to chat.")
    rpc.submit(coding, "Thanks")
    assert toolsets[-1] == ("chat", None)


def test_run_command_executes_safe_command_and_refuses_forbidden(rpc: Rpc, repo: Path) -> None:
    session_id = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"][
        "session_id"
    ]

    ran = rpc.call(
        "code_session.run_command",
        {"session_id": session_id, "command": "echo hello-terminal"},
    )
    assert ran["command"] == "echo hello-terminal"
    assert ran["exit_code"] == 0
    assert "hello-terminal" in ran["output"]
    assert ran["timed_out"] is False

    with pytest.raises(RpcError) as forbidden:
        rpc.call(
            "code_session.run_command",
            {"session_id": session_id, "command": "rm -rf /"},
        )
    assert forbidden.value.code == RpcErrorCode.INVALID_PARAMS
    assert "Command refused:" in forbidden.value.message

    with pytest.raises(RpcError) as unbound:
        rpc.call(
            "code_session.run_command",
            {"session_id": "no-such-session", "command": "echo hi"},
        )
    assert unbound.value.code == RpcErrorCode.SESSION_NOT_FOUND


def test_skills_rpc_lists_categories_and_filters_by_category(rpc: Rpc, repo: Path) -> None:
    for folder, desc in (
        ("formal-money", "Check ledger invariants."),
        ("formal-routines", "Check routine invariants."),
        ("poteto-mode", "Rigorous engineering playbook."),
    ):
        skill_dir = repo / ".claude" / "skills" / folder
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {folder}\ndescription: {desc}\n---\n\n# {folder}\n",
            encoding="utf-8",
        )

    session_id = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"][
        "session_id"
    ]

    all_skills = rpc.call("code_session.skills", {"session_id": session_id})
    categories = {cat["name"]: cat for cat in all_skills["categories"]}
    assert categories["formal"]["count"] == 2
    assert categories["engineering"]["count"] == 1
    assert {entry["name"] for entry in all_skills["skills"]} == {
        "formal-money",
        "formal-routines",
        "poteto-mode",
    }

    filtered = rpc.call(
        "code_session.skills",
        {"session_id": session_id, "category": "formal"},
    )
    assert {cat["name"] for cat in filtered["categories"]} == {"engineering", "formal"}
    assert [entry["name"] for entry in filtered["skills"]] == ["formal-money", "formal-routines"]

    with pytest.raises(RpcError) as missing:
        rpc.call("code_session.skills", {"session_id": "no-such-session"})
    assert missing.value.code == RpcErrorCode.SESSION_NOT_FOUND


def test_create_defaults_harness_accepts_explicit_and_rejects_unknown(rpc: Rpc, repo: Path) -> None:
    defaulted = rpc.call("code_session.create", {"workspace_root": str(repo)})["session"]
    assert defaulted["harness"] == "atlas"
    assert defaulted["external_session_id"] is None

    for harness in ("claude_code", "codex", "acp:opencode"):
        created = rpc.call(
            "code_session.create",
            {"workspace_root": str(repo), "harness": harness},
        )["session"]
        assert created["harness"] == harness
        fetched = rpc.call("code_session.get", {"session_id": created["session_id"]})["session"]
        assert fetched["harness"] == harness

    before = len(rpc.call("code_session.list")["sessions"])
    for bad in ("unknown_harness", "acp:not-registered"):
        with pytest.raises(RpcError) as rejected:
            rpc.call("code_session.create", {"workspace_root": str(repo), "harness": bad})
        assert rejected.value.code == RpcErrorCode.INVALID_PARAMS
    assert len(rpc.call("code_session.list")["sessions"]) == before


def test_each_program_keeps_its_conversation_until_the_chat_moves(
    rpc: Rpc, repo: Path, tmp_path: Path
) -> None:
    session_id = rpc.call(
        "code_session.create",
        {"workspace_root": str(repo), "harness": "claude_code"},
    )["session"]["session_id"]

    with connect() as db:
        kept = ProgramSession("claude_code", "ext-thread-1", seen_through=0)
        code_program_sessions.save(db, session_id, kept, now=10.0)

    kept = rpc.call(
        "code_session.update",
        {"session_id": session_id, "approval_mode": "auto"},
    )["session"]
    assert kept["harness"] == "claude_code"
    assert kept["approval_mode"] == "auto"
    assert kept["external_session_id"] == "ext-thread-1"

    same_harness = rpc.call(
        "code_session.update",
        {"session_id": session_id, "harness": "claude_code"},
    )["session"]
    assert same_harness["external_session_id"] == "ext-thread-1"

    switched = rpc.call(
        "code_session.update",
        {"session_id": session_id, "harness": "codex"},
    )["session"]
    assert switched["harness"] == "codex"
    assert switched["external_session_id"] is None

    back = rpc.call(
        "code_session.update",
        {"session_id": session_id, "harness": "claude_code"},
    )["session"]
    assert back["external_session_id"] == "ext-thread-1"

    other = _repo(tmp_path / "second-repo", branch="dev")
    moved = rpc.call(
        "code_session.update",
        {"session_id": session_id, "workspace_root": str(other)},
    )["session"]
    assert moved["workspace_root"] == str(other)
    assert moved["harness"] == "claude_code"
    assert moved["external_session_id"] is None

    with pytest.raises(RpcError) as invalid:
        rpc.call("code_session.update", {"session_id": session_id, "harness": "not-a-harness"})
    assert invalid.value.code == RpcErrorCode.INVALID_PARAMS


def test_harnesses_rpc_reports_installed_status_for_builtins_and_acp(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_coding_agents.save_acp_harness(
        AcpHarness(
            id="my-custom-acp",
            name="My Custom ACP",
            command="custom-acp-bin",
            args=("acp",),
        )
    )
    installed_bins = {"claude", "opencode", "custom-acp-bin"}

    def fake_find(command: str) -> Path | None:
        return Path(f"/usr/local/bin/{command}") if command in installed_bins else None

    monkeypatch.setattr(config_coding_agents, "find_code_harness_binary", fake_find)

    result = rpc.call("code_session.harnesses")
    by_id = {entry["id"]: entry for entry in result["harnesses"]}

    assert result["harnesses"][0]["id"] == "atlas"
    assert by_id["atlas"]["installed"] is True
    assert by_id["atlas"]["kind"] == "atlas"
    assert by_id["claude_code"]["installed"] is True
    assert by_id["codex"]["installed"] is False
    assert by_id["pi"]["installed"] is False
    assert by_id["acp:opencode"]["installed"] is True
    assert by_id["acp:opencode"]["kind"] == "acp"
    assert by_id["acp:my-custom-acp"]["name"] == "My Custom ACP"
    assert by_id["acp:my-custom-acp"]["installed"] is True
    assert by_id["acp:my-custom-acp"]["command"] == "custom-acp-bin"


def _committed_repo(folder: Path, branch: str = "main") -> Path:
    root = _repo(folder, branch=branch)
    (root / "README.md").write_text("# project\n", encoding="utf-8")
    env = {
        "GIT_AUTHOR_NAME": "Atlas Test",
        "GIT_AUTHOR_EMAIL": "atlas@example.com",
        "GIT_COMMITTER_NAME": "Atlas Test",
        "GIT_COMMITTER_EMAIL": "atlas@example.com",
    }
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, shell=False, env=env)
    subprocess.run(
        ["git", "commit", "-q", "-m", "initial"],
        cwd=root,
        check=True,
        shell=False,
        env=env,
    )
    return root


def test_create_with_worktree_binds_isolated_sibling_under_atlas_worktrees(
    rpc: Rpc, tmp_path: Path
) -> None:
    repo = _committed_repo(tmp_path / "project")

    created = rpc.call(
        "code_session.create",
        {"workspace_root": str(repo), "create_worktree": True},
    )["session"]

    wt_path = Path(created["workspace_root"])
    assert wt_path != repo
    assert wt_path.is_dir()
    assert wt_path.parent == (repo.parent / ".atlas-worktrees").resolve()
    assert created["branch"].startswith("atlas/")
    assert created["repo"] == "project"

    named = rpc.call(
        "code_session.create",
        {
            "workspace_root": str(wt_path),
            "create_worktree": True,
            "worktree_name": "feat/split-view",
        },
    )["session"]
    named_path = Path(named["workspace_root"])
    assert named_path.is_dir()
    assert named_path.parent == (repo.parent / ".atlas-worktrees").resolve()
    assert named["branch"] == "feat/split-view"
    assert named["repo"] == "project"
    assert named_path != wt_path


def test_create_with_worktree_fails_cleanly_for_non_git_invalid_name_or_collision(
    rpc: Rpc, tmp_path: Path
) -> None:
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    with pytest.raises(RpcError) as non_git:
        rpc.call("code_session.create", {"workspace_root": str(plain), "create_worktree": True})
    assert non_git.value.code == RpcErrorCode.INVALID_PARAMS
    assert "git" in non_git.value.message.lower()
    assert rpc.call("code_session.list")["sessions"] == []

    repo = _committed_repo(tmp_path / "project")
    with pytest.raises(RpcError) as bad_name:
        rpc.call(
            "code_session.create",
            {"workspace_root": str(repo), "create_worktree": True, "worktree_name": "bad branch"},
        )
    assert bad_name.value.code == RpcErrorCode.INVALID_PARAMS
    assert rpc.call("code_session.list")["sessions"] == []

    rpc.call(
        "code_session.create",
        {"workspace_root": str(repo), "create_worktree": True, "worktree_name": "feat/dup"},
    )
    with pytest.raises(RpcError) as dup:
        rpc.call(
            "code_session.create",
            {"workspace_root": str(repo), "create_worktree": True, "worktree_name": "feat/dup"},
        )
    assert dup.value.code == RpcErrorCode.INVALID_PARAMS
    assert "exists" in dup.value.message.lower()
    assert len(rpc.call("code_session.list")["sessions"]) == 1


def test_create_with_worktree_on_remote_device_uses_code_git_action(
    client: TestClient, rpc: Rpc
) -> None:
    class _WorktreeDesktop:
        def __init__(self) -> None:
            self.asked: list[tuple[str, Json]] = []

        def answer(self, frame: Json) -> Json:
            method, params = str(frame["method"]), dict(frame["params"])
            self.asked.append((method, params))
            if method == "code.git_context":
                return {
                    "type": "answer",
                    "id": frame["id"],
                    "result": {"root": "/Users/dev/repo", "branch": "main"},
                }
            if method == "code.git_action":
                return {
                    "type": "answer",
                    "id": frame["id"],
                    "result": {
                        "ok": True,
                        "action": "worktree_create",
                        "summary": "Created worktree.",
                        "branch": params["branch"],
                        "worktree_path": f"/Users/dev/{params['worktree_path']}",
                    },
                }
            raise AssertionError(f"unexpected {method}")

    desktop = _WorktreeDesktop()
    with mac_on_the_line(client, "mac_commands") as mac, mac.serving(cast(Any, desktop)):
        created = rpc.call(
            "code_session.create",
            {
                "workspace_root": "/Users/dev/repo",
                "device_id": "mac-1",
                "create_worktree": True,
                "worktree_name": "feat/remote-wt",
            },
        )["session"]

    assert created["workspace_root"] == "/Users/dev/.atlas-worktrees/repo-feat-remote-wt"
    assert created["branch"] == "feat/remote-wt"
    assert created["repo"] == "repo"
    assert created["device_id"] == "mac-1"
    assert [method for method, _ in desktop.asked] == ["code.git_context", "code.git_action"]
    assert desktop.asked[1][1]["action"] == "worktree_create"
    assert desktop.asked[1][1]["branch"] == "feat/remote-wt"
    assert desktop.asked[1][1]["worktree_path"] == ".atlas-worktrees/repo-feat-remote-wt"
