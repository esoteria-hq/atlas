"""Atlas Code session RPCs (`code_session.*`): create (new or binding an existing chat), get, list,
update, detach, the chat list's workspace badges, and `prompt.submit` running a bound session with
the Atlas Code toolset while a regular chat keeps the chat toolset."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.harness.agent import Agent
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
        effort_override="low",
    )
    assert (
        changed["approval_mode"],
        changed["model_override"],
        changed["advisor_model"],
        changed["effort_override"],
    ) == (
        "plan",
        "gpt-x",
        "reviewer-1",
        "low",
    )
    kept = update(step_budget=12)
    assert (
        kept["model_override"],
        kept["advisor_model"],
        kept["effort_override"],
        kept["step_budget"],
    ) == (
        "gpt-x",
        "reviewer-1",
        "low",
        12,
    )
    cleared = update(
        clear_model_override=True, clear_advisor_model=True, clear_effort_override=True
    )
    assert (cleared["model_override"], cleared["advisor_model"], cleared["effort_override"]) == (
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
    assert listed[coding]["code"] == {"workspace": str(repo), "branch": "main"}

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
