"""End-to-end integration tests for Atlas Code (Slice 1 tools + Slice 2 harness together)."""

import json
import subprocess
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from atlas.code_hashline import line_hash
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete, MessageDelta, Thinking, ToolComplete, ToolStart
from atlas.store import code_sessions
from atlas.store.db import connect
from atlas.store.sessions import create_session
from tests.fakes.fake_openai import FakeOpenAI, Reasoning, ToolCall, prompt_sent

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 18, 10, 30, tzinfo=UTC)


def _model_config(name: str = "gpt-6-luna") -> LanguageModelConfig:
    return LanguageModelConfig(
        model=name,
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="high",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )


def _init_git_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "Atlas Dev"], cwd=root, check=True)
    (root / "AGENTS.md").write_text("Run focused unit tests after edits.\n", encoding="utf-8")
    (root / "math_ops.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a - b\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=root, check=True)


def _script_fix_workflow(fake_openai: FakeOpenAI, bug_ref: str) -> None:
    fake_openai.reply(
        Reasoning("enc-1", summary=("**Reading**\n\nInspecting math_ops.py.",)),
        ToolCall("CodeRead", {"path": "math_ops.py"}),
    )
    fake_openai.reply(
        ToolCall(
            "CodeAdvisor",
            {"question": "Confirm fixing subtraction to addition in math_ops.py."},
        ),
    )
    fake_openai.reply("Confirmed: replace `a - b` with `a + b` on line 2 and verify with git diff.")
    fake_openai.reply(
        ToolCall(
            "CodeEdit",
            {
                "path": "math_ops.py",
                "edits": [{"op": "replace", "start_ref": bug_ref, "content": "    return a + b"}],
            },
        ),
    )
    fake_openai.reply(ToolCall("CodeShell", {"command": "git diff --stat"}))
    fake_openai.reply(
        Reasoning("enc-2", summary=("**Verified**\n\nDiff matches expectations.",)),
        "Fixed `add()` in `math_ops.py:2` (`a - b` -> `a + b`).",
    )


async def test_atlas_code_end_to_end_read_edit_advisor_shell_and_stream(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    repo = tmp_path / "sample-repo"
    repo.mkdir()
    _init_git_repo(repo)
    _script_fix_workflow(fake_openai, f"2:{line_hash('    return a - b')}")

    with closing(connect()) as connection:
        create_session(
            connection,
            "code-e2e-1",
            source="chat",
            model="gpt-6-luna",
            now=NOW.timestamp(),
            surface="code",
        )
        code_sessions.upsert(
            connection,
            code_sessions.CodeSession(
                session_id="code-e2e-1",
                workspace_root=str(repo),
                branch="main",
                repo="acme/sample-repo",
                approval_mode="auto",
                advisor_model="gpt-5.6-luna",
                updated_at=NOW.timestamp(),
            ),
        )
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config(),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-e2e-1",
            "Fix the bug in math_ops.py",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        events = [event async for event in run.events]
        await agent.aclose()

    assert run.quiet is False
    assert (repo / "math_ops.py").read_text(encoding="utf-8") == (
        "def add(a: int, b: int) -> int:\n    return a + b\n"
    )
    assert any(isinstance(e, Thinking) for e in events)
    assert any(isinstance(e, MessageDelta) and "math_ops.py:2" in e.text for e in events)
    assert [e.name for e in events if isinstance(e, ToolStart)] == [
        "CodeRead",
        "CodeAdvisor",
        "CodeEdit",
        "CodeShell",
    ]
    assert all(e.ok for e in events if isinstance(e, ToolComplete))
    assert isinstance(events[-1], MessageComplete) and events[-1].status == "complete"
    assert fake_openai.requests[2]["model"] == "gpt-5.6-luna"
    assert not fake_openai.requests[2].get("tools")

    offered_names = {tool["name"] for tool in fake_openai.requests[0]["tools"]}
    assert {
        "CodeRead",
        "CodeEdit",
        "CodeWrite",
        "CodeGrep",
        "CodeGlob",
        "CodeShell",
        "CodeAdvisor",
    } <= offered_names
    assert "SendToUser" not in offered_names
    assert "Run focused unit tests after edits." in prompt_sent(fake_openai.requests[0])
    for req in fake_openai.requests:
        serialized = json.dumps(req.get("input", []))
        assert "accommodation-booking" not in serialized
        assert "advertising-campaigns" not in serialized


async def test_atlas_code_plan_mode_blocks_writes_and_forbidden_shell(
    fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    repo = tmp_path / "plan-repo"
    repo.mkdir()
    _init_git_repo(repo)
    bug_ref = f"2:{line_hash('    return a - b')}"

    fake_openai.reply(
        ToolCall(
            "CodeEdit",
            {
                "path": "math_ops.py",
                "edits": [{"op": "replace", "start_ref": bug_ref, "content": "    return a + b"}],
            },
        ),
        ToolCall("CodeShell", {"command": "curl https://example.com"}),
    )
    fake_openai.reply("Plan ready: switch out of plan mode to apply the edit.")

    with closing(connect()) as connection:
        create_session(
            connection,
            "code-e2e-plan",
            source="chat",
            model="gpt-6-luna",
            now=NOW.timestamp(),
            surface="code",
        )
        code_sessions.upsert(
            connection,
            code_sessions.CodeSession(
                session_id="code-e2e-plan",
                workspace_root=str(repo),
                approval_mode="plan",
                updated_at=NOW.timestamp(),
            ),
        )
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model_config(),
            profile="dev",
            clock=lambda: NOW,
        )
        run = agent.run(
            "code-e2e-plan",
            "Plan the fix in math_ops.py",
            trigger="chat",
            toolset="code",
            surface="code",
        )
        events = [event async for event in run.events]
        await agent.aclose()

    assert "return a - b" in (repo / "math_ops.py").read_text(encoding="utf-8")
    completes = [e for e in events if isinstance(e, ToolComplete)]
    assert len(completes) == 2
    assert all(not e.ok for e in completes)

    req_input = cast(list[dict[str, Any]], fake_openai.requests[1]["input"])
    parsed = [
        cast(dict[str, Any], json.loads(str(item["output"])))
        for item in req_input
        if item.get("type") == "function_call_output"
    ]
    assert any("plan" in str(item.get("error", "")).lower() for item in parsed)
    assert any(
        "webfetch" in str(item.get("error", "")).lower()
        or "forbidden" in str(item.get("error", "")).lower()
        for item in parsed
    )
