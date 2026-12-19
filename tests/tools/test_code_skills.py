"""Hierarchical coding skills: discovery, category clustering, bounded reading, `CodeSkill` tool
dispatch, and `build_code_prompt` injection (Code Mode + collapsed skill tree)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import atlas.tools
from atlas.harness.code_prompt import CodePromptInput, build_code_prompt
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, sessions
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.tools.code_local_exec import CODE_TOOLSET, WorkspaceBoundaryError
from atlas.tools.code_skill_tools import code_skill
from atlas.tools.code_skills import (
    MAX_INDEX_CHARS,
    MAX_SKILL_BYTES,
    build_skill_tree,
    discover_code_skills,
    format_skill_index,
    read_code_skill,
)
from atlas.tools.declarations import ONLY_READS, declared_now, registered_names
from atlas.tools.discovery import defined
from atlas.tools.tool_context import (
    ActionContext,
    DecisionContext,
    ServiceContext,
    ToolContext,
)

assert atlas.tools

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _bind_session(
    db: sqlite3.Connection,
    workspace: Path,
    *,
    session_id: str = "s-skills",
    device_id: str | None = None,
) -> None:
    if sessions.find_session(db, session_id) is None:
        sessions.create_session(
            db,
            session_id,
            source="chat",
            model="test-model",
            now=NOW.timestamp(),
            surface="code",
        )
    code_sessions.upsert(
        db,
        CodeSession(
            session_id=session_id,
            workspace_root=str(workspace),
            device_id=device_id,
            updated_at=NOW.timestamp(),
        ),
    )


def _ctx(db: sqlite3.Connection, *, session_id: str = "s-skills") -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=db,
        services=ServiceContext(),
        decision=DecisionContext(),
        action=ActionContext(),
    )


def _write_skill(
    workspace: Path,
    root_rel: str,
    folder: str,
    *,
    name: str | None = None,
    description: str = "Skill description.",
    category: str | None = None,
    body: str = "# Instructions\nFollow these steps.\n",
) -> Path:
    skill_dir = workspace / root_rel / folder
    skill_dir.mkdir(parents=True, exist_ok=True)
    fm_lines = ["---", f"name: {name or folder}", f"description: {description}"]
    if category is not None:
        fm_lines.append(f"category: {category}")
    fm_lines.append("---")
    content = "\n".join(fm_lines) + "\n\n" + body
    (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")
    return skill_dir


def _populate_synthetic_skills(workspace: Path) -> None:
    names_by_root: list[tuple[str, str, str, str | None]] = [
        # formal (6)
        (".claude/skills", "formal-action-floor", "Verify action floor invariants.", None),
        (".claude/skills", "formal-campaigns", "Verify campaign state transitions.", None),
        (".claude/skills", "formal-money", "Verify financial ledger invariants.", None),
        (".claude/skills", "formal-routines", "Verify routine scheduler invariants.", None),
        (".claude/skills", "formal-vault-sealing", "Verify vault sealing guarantees.", None),
        (".claude/skills", "formal-wake-ups", "Verify wake-up scheduling invariants.", None),
        # verification (5)
        (".claude/skills", "verify-atlas", "Prove changes in the running app.", None),
        (".claude/skills", "verify-contracts", "Check RPC contract parity.", None),
        (".claude/skills", "benchmark-checklist", "Run benchmark gates.", None),
        (".claude/skills", "test-harness", "Run harness regression suite.", None),
        (".atlas/skills", "verify-desktop", "Verify desktop renderer flows.", None),
        # authoring (3)
        (".claude/skills", "create-verification-skill", "Author a new verification skill.", None),
        (".claude/skills", "write-adr", "Draft an architecture decision record.", None),
        (".agents/skills", "create-playbook", "Create a new playbook.", None),
        # planning (4)
        (".claude/skills", "architect", "Design system architecture.", None),
        (".claude/skills", "grill-me", "Interview to clarify design decisions.", None),
        (".claude/skills", "domain-modeling", "Model core domain entities.", None),
        (".claude/skills", "codebase-design", "Review codebase structure.", None),
        # debugging (4)
        (".claude/skills", "diagnosing-bugs", "Root-cause tricky bugs.", None),
        (".claude/skills", "debug-ws", "Debug WebSocket disconnections.", None),
        (".claude/skills", "blast-radius", "Measure change blast radius.", None),
        (".claude/skills", "fix-flaky-test", "Eliminate test flakiness.", None),
        # engineering (4)
        (".claude/skills", "poteto-mode", "Build and prove changes rigorously.", None),
        (".claude/skills", "refactor-module", "Refactor a large module safely.", None),
        (".claude/skills", "implement-feature", "Implement a planned feature.", None),
        (".atlas/skills", "improve-perf", "Profile and optimize hot paths.", None),
        # explicit category override (1)
        (".atlas/skills", "release-cut", "Cut a tagged release.", "release"),
        # general (2)
        (".agents/skills", "full-send", "Ship a PR end-to-end.", None),
        (".claude/skills", "triage-inbox", "Triage incoming issues.", None),
    ]
    for root_rel, folder, desc, cat in names_by_root:
        _write_skill(workspace, root_rel, folder, description=desc, category=cat)
    # Duplicate in lower-priority root should be deduplicated (first root wins).
    _write_skill(
        workspace,
        ".agents/skills",
        "poteto-mode",
        description="Duplicate lower-priority copy.",
    )


def test_tool_registration_and_toolset_wiring() -> None:
    assert "CodeSkill" in registered_names()
    assert "CodeSkill" in CODE_TOOLSET
    assert "CodeScript" in CODE_TOOLSET
    assert "CodeSkill" in defined("code")
    assert "CodeScript" in defined("code")
    decl = declared_now("CodeSkill")
    assert decl is not None and decl.governance.effects == ONLY_READS


def test_hierarchical_clustering_dedup_and_symlink_escape_rejection(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _populate_synthetic_skills(workspace)

    # Create a symlinked skill pointing outside the workspace root.
    outside = tmp_path / "outside-skill"
    outside.mkdir()
    (outside / "SKILL.md").write_text(
        "---\nname: escaped-skill\ndescription: Should never be loaded.\n---\nSecret.\n",
        encoding="utf-8",
    )
    (workspace / ".claude" / "skills" / "escaped-skill").symlink_to(outside)

    skills = discover_code_skills(workspace)
    names = [s.name for s in skills]
    assert len(skills) == 29
    assert "escaped-skill" not in names
    assert names.count("poteto-mode") == 1
    poteto = next(s for s in skills if s.name == "poteto-mode")
    assert poteto.rel_path == ".claude/skills/poteto-mode/SKILL.md"
    assert poteto.category == "engineering"

    release = next(s for s in skills if s.name == "release-cut")
    assert release.category == "release"

    tree = build_skill_tree(skills)
    cat_counts = {cat.name: cat.count for cat in tree}
    assert cat_counts == {
        "authoring": 3,
        "debugging": 4,
        "engineering": 4,
        "formal": 6,
        "general": 2,
        "planning": 4,
        "release": 1,
        "verification": 5,
    }

    index = format_skill_index(workspace)
    assert len(index) < MAX_INDEX_CHARS
    assert "`formal/` (6 skills):" in index
    assert "`engineering/` (4 skills):" in index
    # Collapsed index must not dump every individual skill description flat.
    assert "Verify financial ledger invariants." not in index
    assert "formal-wake-ups" not in index


def test_read_code_skill_sibling_files_truncation_and_traversal_guards(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    skill_dir = _write_skill(
        workspace,
        ".claude/skills",
        "poteto-mode",
        description="Build and prove changes rigorously.",
        body="# Poteto Mode\nMain body.\n",
    )
    playbooks = skill_dir / "playbooks"
    playbooks.mkdir()
    (playbooks / "feature.md").write_text("# Feature Playbook\nStep 1.\n", encoding="utf-8")
    (playbooks / "huge.md").write_text("A" * (MAX_SKILL_BYTES + 512), encoding="utf-8")

    # Outside file for traversal and symlink tests.
    secret = workspace / "SECRET.md"
    secret.write_text("top-secret", encoding="utf-8")
    (skill_dir / "leak.md").symlink_to(secret)

    main = read_code_skill(workspace, "poteto-mode")
    assert main["name"] == "poteto-mode"
    assert main["category"] == "engineering"
    assert main["file"] == "SKILL.md"
    assert main["truncated"] is False
    assert "# Poteto Mode" in main["content"]
    assert "playbooks/feature.md" in main["sibling_files"]
    assert "leak.md" not in main["sibling_files"]

    by_qualified = read_code_skill(
        workspace, "engineering/poteto-mode", file="playbooks/feature.md"
    )
    assert by_qualified["file"] == "playbooks/feature.md"
    assert by_qualified["path"] == ".claude/skills/poteto-mode/playbooks/feature.md"
    assert "# Feature Playbook" in by_qualified["content"]

    capped = read_code_skill(workspace, "poteto-mode", file="playbooks/huge.md")
    assert capped["truncated"] is True
    assert "[truncated at 32 KiB]" in capped["content"]

    with pytest.raises(WorkspaceBoundaryError):
        read_code_skill(workspace, "poteto-mode", file="../../../SECRET.md")
    with pytest.raises(WorkspaceBoundaryError):
        read_code_skill(workspace, "poteto-mode", file=str(secret))
    with pytest.raises(WorkspaceBoundaryError):
        read_code_skill(workspace, "poteto-mode", file="leak.md")
    with pytest.raises(FileNotFoundError):
        read_code_skill(workspace, "no-such-skill")


@pytest.mark.anyio
async def test_code_skill_tool_dispatch_list_expand_read_and_errors(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _populate_synthetic_skills(workspace)
    playbooks = workspace / ".claude" / "skills" / "poteto-mode" / "playbooks"
    playbooks.mkdir()
    (playbooks / "bugfix.md").write_text("# Bugfix\nReproduce first.\n", encoding="utf-8")
    _bind_session(db, workspace)

    # 1. Top-level category listing.
    top = json.loads(await code_skill({"action": "list"}, _ctx(db)))
    assert top["total_skills"] == 29
    cat_names = [item["name"] for item in top["categories"]]
    assert "formal" in cat_names and "engineering" in cat_names

    # 2. Expand one category recursively.
    formal = json.loads(await code_skill({"action": "list", "category": "formal"}, _ctx(db)))
    assert formal["category"] == "formal"
    assert len(formal["skills"]) == 6
    assert any(item["name"] == "formal-wake-ups" for item in formal["skills"])

    # 3. Read skill + sibling file.
    loaded = json.loads(
        await code_skill(
            {"action": "read", "name": "poteto-mode", "file": "playbooks/bugfix.md"},
            _ctx(db),
        )
    )
    assert loaded["name"] == "poteto-mode"
    assert "# Bugfix" in loaded["content"]
    assert "playbooks/bugfix.md" in loaded["sibling_files"]

    # 4. Error paths: missing name, traversal, unbound session, remote device.
    missing_name = json.loads(await code_skill({"action": "read"}, _ctx(db)))
    assert "error" in missing_name

    traversal = json.loads(
        await code_skill({"action": "read", "name": "poteto-mode", "file": "../outside"}, _ctx(db))
    )
    assert traversal["code"] == "workspace_boundary"

    unbound = json.loads(await code_skill({"action": "list"}, _ctx(db, session_id="missing")))
    assert unbound["code"] == "no_workspace"

    _bind_session(db, workspace, session_id="s-remote", device_id="mac-1")
    remote = json.loads(await code_skill({"action": "list"}, _ctx(db, session_id="s-remote")))
    assert remote["code"] == "unsupported_remote"


def test_build_code_prompt_injects_code_mode_and_collapsed_skill_index(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _populate_synthetic_skills(workspace)
    session = CodeSession(
        session_id="code-prompt-skills",
        workspace_root=str(workspace),
        approval_mode="ask",
    )

    with_tools = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=ZoneInfo("UTC"),
            tool_names=("CodeRead", "CodeEdit", "CodeScript", "CodeSkill"),
            code_session=session,
        )
    )
    assert "# Code mode (`CodeScript`)" in with_tools
    assert "## Workspace skills (hierarchical)" in with_tools
    assert "`formal/` (6 skills):" in with_tools
    assert "CodeSkill(action='list', category=...)" in with_tools
    assert "Verify financial ledger invariants." not in with_tools
    assert "offline" in with_tools
    assert "read-only `$HOME`" in with_tools

    without_tools = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=ZoneInfo("UTC"),
            tool_names=("CodeRead", "CodeEdit"),
            code_session=session,
        )
    )
    assert "# Code mode (`CodeScript`)" not in without_tools
    assert "## Workspace skills (hierarchical)" not in without_tools

    remote_session = CodeSession(
        session_id="code-prompt-remote",
        workspace_root=str(workspace),
        device_id="mac-1",
    )
    remote_prompt = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=ZoneInfo("UTC"),
            tool_names=("CodeRead", "CodeScript", "CodeSkill"),
            code_session=remote_session,
        )
    )
    assert "## Workspace skills (hierarchical)" not in remote_prompt


def test_real_repo_skills_stay_compact_in_prompt() -> None:
    skills = discover_code_skills(REPO_ROOT)
    assert len(skills) >= 30
    tree = build_skill_tree(skills)
    assert 3 <= len(tree) <= 12
    index = format_skill_index(REPO_ROOT)
    assert index
    assert len(index) < MAX_INDEX_CHARS


def test_read_code_skill_case_insensitive_category_principle_and_unique_suffix_lookup(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    _write_skill(
        workspace,
        ".claude/skills",
        "implement",
        description="Implement a change.",
        body="# Implement\n",
    )
    principle_dir = _write_skill(
        workspace,
        ".claude/skills",
        "principle-test-behavior-not-implementation",
        description="Test observable behavior.",
        body="# Test Behavior\n",
    )
    _write_skill(
        workspace,
        ".claude/skills",
        "formal-action-floor",
        description="Verify action floor.",
        body="# Action Floor\n",
    )
    _write_skill(
        workspace,
        ".claude/skills",
        "create-verification-skill",
        description="Create a verification skill.",
        body="# Create Verification\n",
    )
    _write_skill(
        workspace,
        ".claude/skills",
        "maintain-verification-skill",
        description="Maintain a verification skill.",
        body="# Maintain Verification\n",
    )
    secret = workspace / "SECRET.md"
    secret.write_text("secret", encoding="utf-8")
    (principle_dir / "escape.md").symlink_to(secret)

    assert read_code_skill(workspace, "engineering/implement")["name"] == "implement"
    assert read_code_skill(workspace, "ENGINEERING/IMPLEMENT")["name"] == "implement"
    assert read_code_skill(workspace, "general/implement")["name"] == "implement"
    assert read_code_skill(workspace, "IMPLEMENT")["name"] == "implement"

    by_principle = read_code_skill(workspace, "test-behavior-not-implementation")
    assert by_principle["name"] == "principle-test-behavior-not-implementation"
    assert "# Test Behavior" in by_principle["content"]

    by_qualified_principle = read_code_skill(workspace, "general/Test-Behavior-Not-Implementation")
    assert by_qualified_principle["name"] == "principle-test-behavior-not-implementation"

    by_unique_suffix = read_code_skill(workspace, "action-floor")
    assert by_unique_suffix["name"] == "formal-action-floor"

    with pytest.raises(FileNotFoundError):
        read_code_skill(workspace, "verification-skill")
    with pytest.raises(FileNotFoundError):
        read_code_skill(workspace, "loor")
    with pytest.raises(FileNotFoundError):
        read_code_skill(workspace, "engineering/")

    with pytest.raises(WorkspaceBoundaryError):
        read_code_skill(workspace, "test-behavior-not-implementation", file="../SECRET.md")
    with pytest.raises(WorkspaceBoundaryError):
        read_code_skill(workspace, "test-behavior-not-implementation", file="escape.md")


def test_real_repo_skill_lookup_resolves_principle_and_qualified_names() -> None:
    loaded = read_code_skill(REPO_ROOT, "test-behavior-not-implementation")
    assert loaded["name"] == "principle-test-behavior-not-implementation"
    assert read_code_skill(REPO_ROOT, "engineering/implement")["name"] == "implement"
    assert read_code_skill(REPO_ROOT, "implement")["name"] == "implement"
