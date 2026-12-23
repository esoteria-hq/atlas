"""Tests for Claude Code & Codex importer: scanning, secret masking/sealing, skill copying and
discovery, JSONL chat import, idempotent dedupe, WS handlers, and CLI integration."""

from __future__ import annotations

import argparse
import dataclasses
import io
import json
import os
import sqlite3
import subprocess
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from atlas import config, paths
from atlas.api import code_import_handlers
from atlas.api.code_importer import apply_code_import, scan_code_import
from atlas.api.contracts.code_import import (
    CodeImportApplyParams,
    CodeImportScanParams,
)
from atlas.code_cli.client import JsonObject
from atlas.code_cli.command import add_command
from atlas.code_cli.render import TerminalRenderer
from atlas.code_cli.runner import CliOptions, run_import_cli
from atlas.code_cli.slash import SlashContext, handle_slash
from atlas.integrations.tokens import load_tokens, read_private
from atlas.store import code_program_sessions, code_sessions, custom_mcp, sessions
from atlas.store.db import connect
from atlas.tools.code_skills import discover_code_skills, read_code_skill

NOW = datetime(2026, 12, 20, 21, 0, tzinfo=UTC)


def _git_repo(folder: Path, branch: str = "main") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", branch], cwd=folder, check=True, shell=False)
    return folder.resolve()


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _write_jsonl(path: Path, lines: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in lines) + "\n", encoding="utf-8")


def _seed_mcp_and_skills(home: Path, workspace: Path) -> None:
    _write_json(
        home / ".claude" / "settings.json",
        {
            "mcpServers": {
                "github": {
                    "command": "npx",
                    "args": [
                        "-y",
                        "@modelcontextprotocol/server-github",
                        "--api-key=raw-arg-secret",
                    ],
                    "env": {
                        "GITHUB_PERSONAL_ACCESS_TOKEN": "ghp_super_secret_token_value",
                        "GITHUB_ORG": "esoteria-hq",
                    },
                },
                "linear": {
                    "url": "https://mcp.linear.app/sse?token=should-never-leak",
                    "headers": {"Authorization": "Bearer lin_secret_bearer_token"},
                },
            }
        },
    )
    _write_json(
        workspace / ".mcp.json",
        {"mcpServers": {"project-docs": {"url": "https://docs.example.com/mcp"}}},
    )
    codex_toml = home / ".codex" / "config.toml"
    codex_toml.parent.mkdir(parents=True, exist_ok=True)
    codex_toml.write_text(
        '[mcp_servers.postgres]\ncommand = "uvx"\nargs = ["mcp-server-postgres"]\n\n'
        '[mcp_servers.postgres.env]\nDATABASE_URL = "postgres://user:topsecret@localhost:5432/app"'
        '\n\n[mcp_servers.sentry]\nurl = "https://mcp.sentry.dev/mcp"\n',
        encoding="utf-8",
    )
    claude_skill = home / ".claude" / "skills" / "deploy-check"
    claude_skill.mkdir(parents=True, exist_ok=True)
    (claude_skill / "SKILL.md").write_text(
        "---\nname: deploy-check\ndescription: Verify release checklist before shipping.\n"
        "---\n\n# Deploy\nCheck migrations.\n",
        encoding="utf-8",
    )
    (claude_skill / "checklist.md").write_text("# Checklist\n- Run tests\n", encoding="utf-8")
    codex_skill = home / ".codex" / "skills" / "sql-audit"
    codex_skill.mkdir(parents=True, exist_ok=True)
    (codex_skill / "SKILL.md").write_text(
        "---\nname: sql-audit\ndescription: Audit SQL queries for index usage.\n"
        "---\n\n# SQL Audit\nExplain queries.\n",
        encoding="utf-8",
    )


def _seed_chats(home: Path, workspace: Path) -> None:
    _write_jsonl(
        home / ".claude" / "projects" / "demo" / "claude-sess-1.jsonl",
        [
            {"type": "summary", "summary": "Fix flaky websocket reconnect"},
            {
                "type": "user",
                "sessionId": "claude-sess-1",
                "cwd": str(workspace),
                "timestamp": "2026-12-20T18:00:00Z",
                "isMeta": True,
                "message": {"role": "user", "content": "Internal meta prompt"},
            },
            {
                "type": "user",
                "sessionId": "claude-sess-1",
                "cwd": str(workspace),
                "timestamp": "2026-12-20T18:01:00Z",
                "message": {"role": "user", "content": "Why does the socket drop on wake?"},
            },
            {
                "type": "assistant",
                "sessionId": "claude-sess-1",
                "cwd": str(workspace),
                "timestamp": "2026-12-20T18:02:00Z",
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": "The heartbeat timer is not reset on resume."}
                    ],
                },
            },
        ],
    )
    _write_jsonl(
        home / ".codex" / "sessions" / "2026" / "12" / "20" / "rollout-codex-1.jsonl",
        [
            {
                "type": "session_meta",
                "payload": {
                    "id": "codex-sess-1",
                    "cwd": str(workspace),
                    "timestamp": "2026-12-20T19:00:00Z",
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "Optimize the sqlite index"}],
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "Added a covering index on updated_at."}
                    ],
                },
            },
        ],
    )


def _seed_claude_and_codex(home: Path, workspace: Path) -> None:
    _seed_mcp_and_skills(home, workspace)
    _seed_chats(home, workspace)


def test_scan_discovers_claude_codex_and_masks_secrets(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = _git_repo(tmp_path / "repo")
    _seed_claude_and_codex(home, workspace)

    with closing(connect()) as db:
        result = scan_code_import(db, workspace_root=workspace, home_dir=home)

    dumped = result.model_dump_json()
    assert "ghp_super_secret_token_value" not in dumped
    assert "lin_secret_bearer_token" not in dumped
    assert "topsecret" not in dumped
    assert "raw-arg-secret" not in dumped
    assert "should-never-leak" not in dumped

    mcp_by_name = {item.name: item for item in result.mcp_servers}
    assert set(mcp_by_name) == {"github", "linear", "project-docs", "postgres", "sentry"}
    assert mcp_by_name["github"].transport == "stdio"
    assert mcp_by_name["github"].env_keys == ["GITHUB_ORG", "GITHUB_PERSONAL_ACCESS_TOKEN"]
    assert "--api-key=***" in mcp_by_name["github"].target
    assert mcp_by_name["linear"].transport == "http"
    assert mcp_by_name["linear"].target == "https://mcp.linear.app/sse"
    assert mcp_by_name["project-docs"].origin == ".mcp.json"
    assert mcp_by_name["postgres"].source == "codex"
    assert mcp_by_name["postgres"].env_keys == ["DATABASE_URL"]
    assert mcp_by_name["sentry"].source == "codex"

    skill_by_name = {item.name: item for item in result.skills}
    assert set(skill_by_name) == {"deploy-check", "sql-audit"}
    assert skill_by_name["deploy-check"].source == "claude"
    assert skill_by_name["sql-audit"].source == "codex"

    chat_by_id = {item.id: item for item in result.chats}
    assert set(chat_by_id) == {"import:claude:claude-sess-1", "import:codex:codex-sess-1"}
    assert chat_by_id["import:claude:claude-sess-1"].title == "Fix flaky websocket reconnect"
    assert chat_by_id["import:claude:claude-sess-1"].message_count == 2
    assert chat_by_id["import:claude:claude-sess-1"].workspace_root == str(workspace)
    assert chat_by_id["import:codex:codex-sess-1"].title == "Optimize the sqlite index"
    assert chat_by_id["import:codex:codex-sess-1"].message_count == 2


def _assert_imported_artifacts(db: Any, workspace: Path) -> None:
    saved_by_name = {item.name: item for item in custom_mcp.listing(db)}
    gh = saved_by_name["github"]
    assert gh.transport == "stdio"
    assert gh.env_keys == ("GITHUB_TOKEN",)
    cred_path = paths.credentials_dir() / f"{gh.credential_id}.json"
    assert "ghp_sealed_secret_123" not in cred_path.read_text(encoding="utf-8")
    assert read_private(cred_path) == {"secrets": {"GITHUB_TOKEN": "ghp_sealed_secret_123"}}

    lin = saved_by_name["linear"]
    assert lin.auth == "bearer"
    tok = load_tokens(lin.credential_id)
    assert tok is not None and tok.access_token == "lin_sealed_bearer_456"

    assert (paths.skills_dir() / "deploy-check" / "SKILL.md").is_file()
    assert (paths.skills_dir() / "deploy-check" / "checklist.md").is_file()
    assert (paths.skills_dir() / "sql-audit" / "SKILL.md").is_file()
    assert {"deploy-check", "sql-audit"} <= {item.name for item in discover_code_skills(workspace)}
    loaded_skill = read_code_skill(workspace, "deploy-check")
    assert "Check migrations." in loaded_skill["content"]
    assert "checklist.md" in loaded_skill["sibling_files"]

    bound_list = code_sessions.list_sessions(db)
    assert len(bound_list) == 2
    kept = {
        item.session_id: code_program_sessions.get(db, item.session_id, "claude_code")
        for item in bound_list
    }
    claude_bound = next(
        item
        for item in bound_list
        if (program := kept[item.session_id]) and program.program_session_id == "claude-sess-1"
    )
    assert claude_bound.workspace_root == str(workspace)
    assert claude_bound.branch == "main"
    history = sessions.display_history(db, claude_bound.session_id)
    assert [m.role for m in history] == ["user", "assistant"]
    assert "Why does the socket drop on wake?" in history[0].content


def test_apply_imports_seals_secrets_copies_skills_and_deduplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    workspace = _git_repo(tmp_path / "repo")
    _seed_claude_and_codex(home, workspace)
    caps = dataclasses.replace(
        config.capabilities(), local_stdio_mcp=True, allow_loopback_endpoints=True
    )
    monkeypatch.setattr(config, "capabilities", lambda: caps)
    _write_json(
        home / ".claude" / "settings.json",
        {
            "mcpServers": {
                "github": {
                    "command": "npx",
                    "args": ["-y", "@modelcontextprotocol/server-github"],
                    "env": {"GITHUB_TOKEN": "ghp_sealed_secret_123"},
                },
                "linear": {
                    "url": "https://mcp.linear.app/sse",
                    "headers": {"Authorization": "Bearer lin_sealed_bearer_456"},
                },
            }
        },
    )

    with closing(connect()) as db:
        all_scan = scan_code_import(db, workspace_root=workspace, home_dir=home)
        applied = apply_code_import(
            db,
            CodeImportApplyParams(
                workspace_root=str(workspace),
                source="all",
                mcp_ids=[item.id for item in all_scan.mcp_servers],
                skill_ids=[item.id for item in all_scan.skills],
                chat_ids=[item.id for item in all_scan.chats],
            ),
            now=NOW.timestamp(),
            home_dir=home,
        )
        assert applied.errors == []
        assert (applied.imported.mcp_servers, applied.imported.skills, applied.imported.chats) == (
            5,
            2,
            2,
        )
        assert len(applied.imported_session_ids) == 2

        _assert_imported_artifacts(db, workspace)

        rescan = scan_code_import(db, workspace_root=workspace, home_dir=home)
        assert all(item.already_imported for item in rescan.mcp_servers)
        assert all(item.already_imported for item in rescan.skills)
        assert all(item.already_imported for item in rescan.chats)

        second = apply_code_import(
            db,
            CodeImportApplyParams(workspace_root=str(workspace), source="all", import_all=True),
            now=NOW.timestamp() + 10,
            home_dir=home,
        )
        assert (second.imported.mcp_servers, second.imported.skills, second.imported.chats) == (
            0,
            0,
            0,
        )
        assert (second.skipped.mcp_servers, second.skipped.skills, second.skipped.chats) == (
            5,
            2,
            2,
        )
        assert len(custom_mcp.listing(db)) == 5
        assert len(code_sessions.list_sessions(db)) == 2


def test_scan_caps_recent_chats_at_20_and_rejects_skill_symlink_escape(tmp_path: Path) -> None:
    home = tmp_path / "home"
    outside = tmp_path / "outside-secret"
    outside.mkdir()
    (outside / "SKILL.md").write_text("---\nname: escaped\n---\nsecret\n", encoding="utf-8")

    skills_dir = home / ".claude" / "skills"
    skills_dir.mkdir(parents=True)
    os.symlink(outside, skills_dir / "escaped")

    for idx in range(25):
        chat_path = home / ".claude" / "projects" / "many" / f"chat-{idx:02d}.jsonl"
        _write_jsonl(
            chat_path,
            [
                {
                    "type": "user",
                    "sessionId": f"s-{idx:02d}",
                    "timestamp": 1_700_000_000 + idx * 60,
                    "message": {"role": "user", "content": f"Prompt number {idx}"},
                }
            ],
        )
        os.utime(chat_path, (1_700_000_000 + idx * 60, 1_700_000_000 + idx * 60))

    with closing(connect()) as db:
        result = scan_code_import(db, home_dir=home)
    assert result.skills == []
    assert len(result.chats) == 20
    assert result.chats[0].id == "import:claude:s-24"


@pytest.mark.anyio
async def test_handlers_export_contracts_and_run_scan_and_apply(tmp_path: Path) -> None:
    names = [answer.method.name for answer in code_import_handlers.CODE_IMPORT_ANSWERS]
    assert names == ["code_import.scan", "code_import.apply"]

    home = tmp_path / "home"
    workspace = _git_repo(tmp_path / "repo")
    _seed_claude_and_codex(home, workspace)

    class _FakeConn:
        def __init__(self, database: sqlite3.Connection) -> None:
            self.database = database

        def now(self) -> float:
            return NOW.timestamp()

    with (
        closing(connect()) as db,
        patch("atlas.api.code_importer.Path.home", return_value=home),
    ):
        conn: Any = _FakeConn(db)
        scanned = await code_import_handlers.scan(
            conn, CodeImportScanParams(workspace_root=str(workspace), source="codex")
        )
        assert all(item.source == "codex" for item in scanned.mcp_servers)
        assert all(item.source == "codex" for item in scanned.skills)
        assert all(item.source == "codex" for item in scanned.chats)

        applied = await code_import_handlers.apply(
            conn,
            CodeImportApplyParams(
                workspace_root=str(workspace),
                source="codex",
                skill_ids=[item.id for item in scanned.skills],
                chat_ids=[item.id for item in scanned.chats],
            ),
        )
        assert applied.imported.skills == 1
        assert applied.imported.chats == 1


class _FakeCliWsClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, JsonObject]] = []
        self.responses: dict[str, JsonObject | Callable[[JsonObject], JsonObject]] = {}

    async def call(
        self,
        method: str,
        params: JsonObject | None = None,
        *,
        keyed: bool = False,
        wait_seconds: float = 120.0,
    ) -> JsonObject:
        del keyed, wait_seconds
        body = dict(params or {})
        self.calls.append((method, body))
        handler = self.responses.get(method)
        if callable(handler):
            return handler(body)
        return dict(handler) if isinstance(handler, dict) else {}


@pytest.mark.anyio
async def test_cli_import_flags_runner_and_slash_command(tmp_path: Path) -> None:
    parser = argparse.ArgumentParser(prog="atlas")
    sub = parser.add_subparsers(dest="command", required=True)
    add_command(sub)
    parsed = parser.parse_args(["code", "--import", "--import-source", "claude", "--dry-run"])
    assert parsed.run_import is True
    assert parsed.import_source == "claude"
    assert parsed.dry_run is True

    fake: Any = _FakeCliWsClient()
    fake.responses["code_import.scan"] = {
        "mcp_servers": [
            {
                "id": "claude:mcp:github",
                "source": "claude",
                "name": "github",
                "transport": "stdio",
                "target": "npx server-github",
                "env_keys": ["GITHUB_TOKEN"],
                "origin": "~/.claude/settings.json",
                "already_imported": False,
            }
        ],
        "skills": [],
        "chats": [],
    }
    fake.responses["code_import.apply"] = {
        "imported": {"mcp_servers": 1, "skills": 0, "chats": 0},
        "skipped": {"mcp_servers": 0, "skills": 0, "chats": 0},
        "errors": [],
        "imported_session_ids": [],
    }

    buf = io.StringIO()
    ui = TerminalRenderer(out=buf, color=False)
    code = await run_import_cli(
        fake,
        CliOptions(workspace=tmp_path, run_import=True, import_source="claude", dry_run=True),
        ui,
    )
    assert code == 0
    assert "github" in buf.getvalue()
    assert [m for m, _ in fake.calls] == ["code_import.scan"]

    # Slash /import confirms and applies.
    slash_buf = io.StringIO()

    async def _confirm(_prompt: str) -> str | None:
        return "y"

    ctx = SlashContext(
        client=fake,
        session={"session_id": "s-1", "workspace_root": str(tmp_path)},
        ui=TerminalRenderer(out=slash_buf, color=False),
        read_line=_confirm,
    )
    outcome = await handle_slash("/import claude", ctx)
    assert outcome == "continue"
    assert "Imported 1 MCP servers" in slash_buf.getvalue()
    assert any(method == "code_import.apply" for method, _ in fake.calls)


def test_scan_and_import_antigravity_and_gemini_cli_with_live_resume(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = _git_repo(tmp_path / "repo")

    agy_transcript = (
        home
        / ".orca"
        / "agy-sessions"
        / "sess-abc"
        / "brain"
        / "agy-conv-99"
        / ".system_generated"
        / "logs"
        / "transcript.jsonl"
    )
    _write_jsonl(
        agy_transcript,
        [
            {
                "step_index": 0,
                "source": "SYSTEM",
                "type": "SYSTEM_MESSAGE",
                "created_at": "2026-12-21T10:00:00Z",
                "content": "System prompt noise",
            },
            {
                "step_index": 1,
                "source": "USER_EXPLICIT",
                "type": "USER_INPUT",
                "created_at": "2026-12-21T10:01:00Z",
                "cwd": str(workspace),
                "content": (
                    "<USER_REQUEST>\nRefactor the diff viewer\n</USER_REQUEST>\n"
                    "<ADDITIONAL_METADATA>\nThe current local time is: 2026-12-21.\n"
                    "</ADDITIONAL_METADATA>"
                ),
            },
            {
                "step_index": 2,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-21T10:02:00Z",
                "content": "Refactored diff viewer cleanly.",
            },
        ],
    )
    gemini_chat = home / ".gemini" / "tmp" / "proj-hash" / "chats" / "session-2026-12-21.json"
    _write_json(
        gemini_chat,
        {
            "sessionId": "gem-sess-42",
            "cwd": str(workspace),
            "lastUpdated": "2026-12-21T11:00:00Z",
            "messages": [
                {"type": "user", "content": "Add unit tests for parser"},
                {"type": "gemini", "content": [{"text": "Added 4 unit tests."}]},
            ],
        },
    )

    with closing(connect()) as db:
        scanned = scan_code_import(
            db, workspace_root=workspace, source="antigravity", home_dir=home
        )
        by_id = {chat.id: chat for chat in scanned.chats}
        assert set(by_id) == {"import:antigravity:agy-conv-99", "import:antigravity:gem-sess-42"}
        assert by_id["import:antigravity:agy-conv-99"].title == "Refactor the diff viewer"
        assert by_id["import:antigravity:agy-conv-99"].message_count == 2
        assert by_id["import:antigravity:agy-conv-99"].total_message_count == 2
        assert by_id["import:antigravity:agy-conv-99"].trimmed is False
        assert by_id["import:antigravity:gem-sess-42"].title == "Add unit tests for parser"

        applied = apply_code_import(
            db,
            CodeImportApplyParams(
                workspace_root=str(workspace),
                source="antigravity",
                chat_ids=["import:antigravity:agy-conv-99"],
            ),
            now=NOW.timestamp(),
            home_dir=home,
        )
        assert applied.imported.chats == 1
        assert len(applied.imported_session_ids) == 1
        sid = applied.imported_session_ids[0]
        bound = code_sessions.get(db, sid)
        assert bound is not None
        assert bound.harness == "antigravity"
        kept = code_program_sessions.get(db, sid, "antigravity")
        assert kept is not None and kept.program_session_id == "agy-conv-99"
        history = sessions.display_history(db, sid)
        assert [(m.role, m.content) for m in history] == [
            ("user", "Refactor the diff viewer"),
            ("assistant", "Refactored diff viewer cleanly."),
        ]

        rescan = scan_code_import(db, workspace_root=workspace, source="antigravity", home_dir=home)
        rescan_by_id = {chat.id: chat for chat in rescan.chats}
        assert rescan_by_id["import:antigravity:agy-conv-99"].already_imported is True
        assert rescan_by_id["import:antigravity:gem-sess-42"].already_imported is False


def test_long_chat_preserves_most_recent_500_messages_and_total_count(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = _git_repo(tmp_path / "repo")
    rows = [
        {
            "type": "user" if i % 2 == 0 else "assistant",
            "sessionId": "claude-long-1",
            "cwd": str(workspace),
            "timestamp": 1_700_000_000 + i,
            "message": {
                "role": "user" if i % 2 == 0 else "assistant",
                "content": f"Message #{i}",
            },
        }
        for i in range(620)
    ]
    _write_jsonl(home / ".claude" / "projects" / "long" / "claude-long-1.jsonl", rows)

    with closing(connect()) as db:
        scanned = scan_code_import(db, workspace_root=workspace, source="claude", home_dir=home)
        assert len(scanned.chats) == 1
        chat = scanned.chats[0]
        assert chat.message_count == 500
        assert chat.total_message_count == 620
        assert chat.trimmed is True

        applied = apply_code_import(
            db,
            CodeImportApplyParams(
                workspace_root=str(workspace),
                source="claude",
                chat_ids=[chat.id],
            ),
            now=NOW.timestamp(),
            home_dir=home,
        )
        sid = applied.imported_session_ids[0]
        bound = code_sessions.get(db, sid)
        assert bound is not None and bound.harness == "claude_code"
        kept = code_program_sessions.get(db, sid, "claude_code")
        assert kept is not None and kept.program_session_id == "claude-long-1"
        history = sessions.display_history(db, sid)
        assert len(history) == 500
        assert history[0].content == "Message #120"
        assert history[-1].content == "Message #619"


def test_preserve_harness_flag_controls_upstream_harness_binding(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = _git_repo(tmp_path / "repo")
    _seed_chats(home, workspace)

    with closing(connect()) as db:
        res_off = apply_code_import(
            db,
            CodeImportApplyParams(
                workspace_root=str(workspace),
                source="claude",
                chat_ids=["import:claude:claude-sess-1"],
                preserve_harness=False,
            ),
            now=NOW.timestamp(),
            home_dir=home,
        )
        bound_off = code_sessions.get(db, res_off.imported_session_ids[0])
        assert bound_off is not None and bound_off.harness == "atlas"

        res_on = apply_code_import(
            db,
            CodeImportApplyParams(
                workspace_root=str(workspace),
                source="all",
                chat_ids=["import:codex:codex-sess-1"],
            ),
            now=NOW.timestamp() + 1,
            home_dir=home,
        )
        bound_on = code_sessions.get(db, res_on.imported_session_ids[0])
        assert bound_on is not None and bound_on.harness == "codex"
