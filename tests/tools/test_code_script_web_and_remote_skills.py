"""Tests for Upgrade #4: smarter `CodeScript` (`declare const tools`, `tools.*` namespace,
`webSearch`/`webFetch`, scrubbed runner env) and remote desktop parity (`CodeSkill`,
`code_session.skills`, and `build_code_prompt` with remote instructions + skill index)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

import atlas.tools
from atlas.api import code_session_handlers
from atlas.api.contracts.code_sessions import CodeSessionSkillsParams
from atlas.api.contracts.code_tools import (
    CodeSkillsCategory,
    CodeSkillsItem,
    CodeSkillsParams,
    CodeSkillsResult,
)
from atlas.harness.code_prompt import CodePromptInput, build_code_prompt
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, sessions
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.tools.code_script_exec import ScriptWebHandlers, run_script, scrubbed_runner_env
from atlas.tools.code_script_tools import CODE_SCRIPT_TS_SURFACE, code_script
from atlas.tools.code_skill_tools import code_skill
from atlas.tools.declarations import declared_now
from atlas.tools.tool_context import (
    ActionContext,
    DecisionContext,
    JsonObject,
    ServiceContext,
    ToolContext,
)

assert atlas.tools

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _bind_session(
    db: sqlite3.Connection,
    workspace: Path,
    *,
    session_id: str,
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


def _ctx(
    db: sqlite3.Connection,
    *,
    session_id: str,
    services: ServiceContext | None = None,
) -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=db,
        services=services or ServiceContext(),
        decision=DecisionContext(),
        action=ActionContext(),
    )


@dataclass(frozen=True)
class _FakeAnswer:
    device_id: str
    result: JsonObject


class _FakeDeviceLine:
    def __init__(self, responses: dict[str, JsonObject]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, JsonObject, str | None]] = []

    async def ask(
        self,
        connector: str,
        method: str,
        payload: JsonObject,
        *,
        within_s: float = 30.0,
        stopped: Any = None,
        device_id: str | None = None,
        changes: bool = False,
    ) -> _FakeAnswer:
        _ = (within_s, stopped, changes)
        self.calls.append((connector, method, dict(payload), device_id))
        key = f"{method}:{payload.get('action', '')}"
        result = self.responses.get(key) or self.responses[method]
        return _FakeAnswer(device_id=device_id or "mac-1", result=result)


@dataclass
class _FakeConnection:
    database: sqlite3.Connection


@pytest.mark.anyio
async def test_code_script_tools_namespace_web_batching_and_ts_surface(tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("alpha\nbeta\n", encoding="utf-8")

    decl = declared_now("CodeScript")
    assert decl is not None
    description = str(decl.schema.get("description") or "")
    assert "declare const tools:" in CODE_SCRIPT_TS_SURFACE
    assert "declare const tools:" in description
    assert "webSearch(" in description
    assert "webFetch(" in description

    seen_queries: list[tuple[str, int]] = []
    seen_urls: list[str] = []

    async def fake_search(query: str, max_results: int) -> JsonObject:
        seen_queries.append((query, max_results))
        return {"results": [{"title": "Atlas Docs", "url": "https://example.com/docs"}]}

    async def fake_fetch(url: str) -> JsonObject:
        seen_urls.append(url)
        return {"pages": [{"url": url, "text": "# Atlas Docs\nWorks cleanly."}]}

    script = """
    const file = await tools.read("hello.txt");
    const found = await tools.webSearch("atlas docs", { max_results: 3 });
    const firstUrl = found.results[0].url;
    const page = await webFetch(firstUrl);
    return {
      lines: file.total_lines,
      url: firstUrl,
      snippet: page.pages[0].text,
    };
    """
    result = await run_script(
        tmp_path,
        script,
        web_handlers=ScriptWebHandlers(search=fake_search, fetch=fake_fetch),
    )

    assert result["ok"] is True
    assert result["tool_calls"] == 3
    assert seen_queries == [("atlas docs", 3)]
    assert seen_urls == ["https://example.com/docs"]
    payload = json.loads(result["output"])
    assert payload == {
        "lines": 2,
        "url": "https://example.com/docs",
        "snippet": "# Atlas Docs\nWorks cleanly.",
    }


@pytest.mark.anyio
async def test_code_script_web_unavailable_surfaces_clear_error(
    db: sqlite3.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bind_session(db, tmp_path, session_id="s-noweb")
    monkeypatch.setattr("atlas.tools.research.route", lambda: None)
    monkeypatch.setattr("atlas.tools.research._subscription_configured", lambda: False)

    raw = await code_script(
        {"code": 'return await tools.webSearch("python");'},
        _ctx(db, session_id="s-noweb"),
    )
    parsed = json.loads(raw)
    assert parsed["ok"] is False
    assert "webSearch is not available" in str(parsed["error"])


def test_scrubbed_runner_env_strips_secrets_and_keeps_runtime_vars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setenv("MY_CUSTOM_SECRET_VAL", "shh")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_123")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIA123")
    monkeypatch.setenv("NODE_API_KEY", "should-be-stripped")
    monkeypatch.setenv("NODE_OPTIONS", "--max-old-space-size=512")

    env = scrubbed_runner_env()
    assert "PATH" in env
    assert env.get("NODE_OPTIONS") == "--max-old-space-size=512"
    for blocked in (
        "OPENAI_API_KEY",
        "MY_CUSTOM_SECRET_VAL",
        "GITHUB_TOKEN",
        "AWS_ACCESS_KEY_ID",
        "NODE_API_KEY",
    ):
        assert blocked not in env


@pytest.mark.anyio
async def test_code_skill_routes_list_and_read_over_remote_device(
    db: sqlite3.Connection,
    tmp_path: Path,
) -> None:
    _bind_session(db, tmp_path, session_id="s-remote-skill", device_id="mac-9")
    fake_devices = _FakeDeviceLine(
        {
            "code.skills:list": {
                "categories": [
                    {"name": "formal", "count": 2, "summary": "formal-a, formal-b"},
                    {"name": "engineering", "count": 1, "summary": "poteto-mode"},
                ],
                "skills": [
                    {
                        "name": "formal-a",
                        "category": "formal",
                        "description": "Check formal A.",
                        "path": ".claude/skills/formal-a/SKILL.md",
                    }
                ],
                "total_skills": 3,
            },
            "code.skills:read": {
                "name": "poteto-mode",
                "path": ".claude/skills/poteto-mode/playbooks/bugfix.md",
                "content": "# Bugfix\nVerify first.",
                "sibling_files": ["playbooks/bugfix.md"],
                "truncated": False,
            },
        }
    )
    context = _ctx(
        db,
        session_id="s-remote-skill",
        services=ServiceContext(
            devices=fake_devices  # pyright: ignore[reportArgumentType] - test double implements ask()
        ),
    )

    top = json.loads(await code_skill({"action": "list"}, context))
    assert top["total_skills"] == 3
    assert [c["name"] for c in top["categories"]] == ["formal", "engineering"]

    expanded = json.loads(await code_skill({"action": "list", "category": "formal"}, context))
    assert expanded["category"] == "formal"
    assert expanded["available_categories"] == ["formal", "engineering"]
    assert len(expanded["skills"]) == 1

    loaded = json.loads(
        await code_skill(
            {"action": "read", "name": "poteto-mode", "file": "playbooks/bugfix.md"},
            context,
        )
    )
    assert loaded["name"] == "poteto-mode"
    assert "# Bugfix" in loaded["content"]
    assert fake_devices.calls[0][1] == "code.skills"
    assert fake_devices.calls[2][2]["file"] == "playbooks/bugfix.md"
    assert fake_devices.calls[2][3] == "mac-9"


@pytest.mark.anyio
async def test_code_session_skills_rpc_routes_to_remote_device(
    db: sqlite3.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _bind_session(db, tmp_path, session_id="s-rpc-remote", device_id="mac-42")
    asked_params: list[tuple[str, CodeSkillsParams]] = []

    async def fake_ask_device(
        connection: Any,
        device: str,
        params: Any,
        result_model: Any,
        *,
        within_s: float = 30.0,
    ) -> Any:
        _ = (connection, result_model, within_s)
        assert isinstance(params, CodeSkillsParams)
        asked_params.append((device, params))
        return CodeSkillsResult(
            categories=[CodeSkillsCategory(name="formal", count=1, summary="formal-money")],
            skills=[
                CodeSkillsItem(
                    name="formal-money",
                    category="formal",
                    description="Check ledger.",
                    path=".claude/skills/formal-money/SKILL.md",
                )
            ],
            total_skills=1,
        )

    monkeypatch.setattr(code_session_handlers, "ask_device", fake_ask_device)

    result = await code_session_handlers.skills(
        _FakeConnection(database=db),  # pyright: ignore[reportArgumentType] - fake rpc double in test
        CodeSessionSkillsParams(session_id="s-rpc-remote", category="formal"),
    )
    assert len(asked_params) == 1
    assert asked_params[0][0] == "mac-42"
    assert asked_params[0][1].action == "list"
    assert asked_params[0][1].category == "formal"
    assert [cat.name for cat in result.categories] == ["formal"]
    assert [item.name for item in result.skills] == ["formal-money"]


def test_build_code_prompt_renders_remote_instructions_and_skill_index() -> None:
    session = CodeSession(
        session_id="s-prompt-remote",
        workspace_root="/Users/dev/project",
        device_id="mac-1",
        repo="acme/project",
        branch="main",
        approval_mode="ask",
    )
    prompt = build_code_prompt(
        CodePromptInput(
            started_at=NOW,
            zone=ZoneInfo("UTC"),
            tool_names=("CodeRead", "CodeScript", "CodeSkill"),
            code_session=session,
            remote_instructions=(("AGENTS.md", "Run tests before finishing."),),
            remote_skill_index="- `formal/` (2 skills): formal-a, formal-b",
        )
    )
    assert "tools.<name>(...)" in prompt
    assert "## Repository instructions (`AGENTS.md`)" in prompt
    assert "Run tests before finishing." in prompt
    assert "## Workspace skills (hierarchical)" in prompt
    assert "- `formal/` (2 skills): formal-a, formal-b" in prompt
