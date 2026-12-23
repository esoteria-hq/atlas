from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

import atlas.tools
from atlas.harness.code_step_detail import extract_code_detail
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, sessions
from atlas.store.code_sessions import CodeApprovalMode, CodeSession
from atlas.store.db import connect
from atlas.tools.auto_review_calls import only_looks
from atlas.tools.code_script_tools import code_script
from atlas.tools.declarations import registered_names
from atlas.tools.step_words import step_words
from atlas.tools.tool_context import (
    ActionContext,
    DecisionContext,
    JsonObject,
    RunContext,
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
    session_id: str = "s-script",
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
            device_id=None,
            approval_mode=approval_mode,
            updated_at=1_700_000_000.0,
        ),
    )


def _ctx(
    db: sqlite3.Connection,
    *,
    session_id: str = "s-script",
    decision: DecisionContext | None = None,
    action: ActionContext | None = None,
    run_state: RunContext | None = None,
) -> ToolContext:
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=db,
        services=ServiceContext(),
        run_state=run_state or RunContext(),
        decision=decision or DecisionContext(),
        action=action or ActionContext(),
    )


def test_code_script_registration_effects_and_step_words() -> None:
    assert "CodeScript" in registered_names()
    assert only_looks("CodeScript", {"code": "return 1;", "allow_mutations": False}) is True
    assert only_looks("CodeScript", {"code": "return 1;"}) is True
    assert only_looks("CodeScript", {"code": "return 1;", "allow_mutations": True}) is False

    words = step_words("CodeScript", {"code": "return 1;"})
    assert words.doing == "Running a workspace script"
    assert words.did == "Ran a workspace script"


def test_code_script_multi_call_batching_and_distilled_output(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    (tmp_path / "alpha.py").write_text("TOKEN = 'alpha-1'\n", encoding="utf-8")
    (tmp_path / "beta.py").write_text("TOKEN = 'beta-2'\n", encoding="utf-8")
    (tmp_path / "gamma.txt").write_text("ignored\n", encoding="utf-8")
    _bind_session(db, tmp_path, approval_mode="plan")

    script = """
    const listed = await glob("*.py");
    const searched = await grep("TOKEN");
    const values = [];
    for (const f of listed.files.sort()) {
      const content = await read(f);
      values.push({ path: f, lines: content.total_lines });
    }
    console.log("matched=" + searched.total_matches);
    return { files: values, count: searched.total_matches };
    """
    raw = asyncio.run(code_script({"code": script}, _ctx(db)))
    parsed = json.loads(raw)

    assert parsed["ok"] is True
    assert parsed["error"] is None
    assert parsed["mutated"] is False
    assert parsed["timed_out"] is False
    assert parsed["tool_calls"] >= 4
    assert "matched=2" in parsed["output"]
    assert "alpha.py" in parsed["output"]
    assert "beta.py" in parsed["output"]

    detail = extract_code_detail("CodeScript", raw)
    assert detail is not None
    assert detail["kind"] == "script"
    assert detail["tool_calls"] == parsed["tool_calls"]
    assert detail["mutated"] is False
    assert detail["timed_out"] is False
    assert "matched=2" in detail["output"]


def test_code_script_no_premature_internal_truncation_and_final_spill(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    # Write a 45 KiB file (larger than the 32 KiB CodeRead spill limit) with a needle at the end.
    lines = [f"line-{i:04d} " + ("x" * 70) for i in range(600)]
    lines.append("NEEDLE_AT_THE_VERY_END=42")
    (tmp_path / "large.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _bind_session(db, tmp_path, approval_mode="auto")

    # 1. Script reads the entire 45 KiB file without premature truncation and returns 1 line.
    find_needle = """
    const doc = await read("large.txt");
    const found = doc.content.split("\\n").find((l) => l.includes("NEEDLE_AT_THE_VERY_END"));
    return { len: doc.content.length, truncated: doc.truncated, found };
    """
    res1 = json.loads(asyncio.run(code_script({"code": find_needle}, _ctx(db))))
    assert res1["ok"] is True
    assert res1["truncated"] is False
    assert res1["spilled_path"] is None
    body = json.loads(res1["output"])
    assert body["len"] > 40_000
    assert body["truncated"] is False
    assert "NEEDLE_AT_THE_VERY_END=42" in body["found"]
    # No intermediate read spill files should have been created.
    outputs_dir = tmp_path / ".atlas-code" / "outputs"
    assert not outputs_dir.exists()

    # 2. Returning >16 KiB from the script spills ONCE at the return boundary.
    spill_script = 'return "A".repeat(25000);'
    res2 = json.loads(asyncio.run(code_script({"code": spill_script}, _ctx(db))))
    assert res2["ok"] is True
    assert res2["truncated"] is True
    assert isinstance(res2["spilled_path"], str)
    assert res2["spilled_path"].startswith(".atlas-code/outputs/script-")
    spilled_file = tmp_path / res2["spilled_path"]
    assert spilled_file.exists()
    assert len(spilled_file.read_text(encoding="utf-8")) == 25_000


def test_code_script_sandbox_isolation(db: sqlite3.Connection, tmp_path: Path) -> None:
    _bind_session(db, tmp_path, approval_mode="auto")

    script = """
    const checks = {
      hasProcess: typeof process !== "undefined",
      hasRequire: typeof require !== "undefined",
      evalBlocked: false,
      fnBlocked: false,
    };
    try { eval("1 + 1"); } catch (e) { checks.evalBlocked = true; }
    try { new Function("return 1")(); } catch (e) { checks.fnBlocked = true; }
    return checks;
    """
    res = json.loads(asyncio.run(code_script({"code": script}, _ctx(db))))
    assert res["ok"] is True
    checks = json.loads(res["output"])
    assert checks == {
        "hasProcess": False,
        "hasRequire": False,
        "evalBlocked": True,
        "fnBlocked": True,
    }


def test_code_script_read_only_blocks_mutations_and_forbidden_shell(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    (tmp_path / "note.txt").write_text("hello\n", encoding="utf-8")
    _bind_session(db, tmp_path, approval_mode="auto")

    script = """
    const results = {};
    try {
      await write("new.txt", "data");
      results.write = "allowed";
    } catch (e) {
      results.write = e.message;
    }
    try {
      await edit("note.txt", { old_string: "hello", new_string: "bye" });
      results.edit = "allowed";
    } catch (e) {
      results.edit = e.message;
    }
    try {
      await shell("touch should_not_exist.txt");
      results.shellMut = "allowed";
    } catch (e) {
      results.shellMut = e.message;
    }
    const ro = await shell("echo safe-read");
    results.shellRo = ro.output.trim();
    return results;
    """
    res = json.loads(asyncio.run(code_script({"code": script, "allow_mutations": False}, _ctx(db))))
    assert res["ok"] is True
    assert res["mutated"] is False
    data = json.loads(res["output"])
    assert "allow_mutations=false" in data["write"]
    assert "allow_mutations=false" in data["edit"]
    assert "allow_mutations=false" in data["shellMut"]
    assert data["shellRo"] == "safe-read"
    assert not (tmp_path / "new.txt").exists()
    assert not (tmp_path / "should_not_exist.txt").exists()

    # Forbidden shell commands are ALWAYS refused even when allow_mutations=True.
    forbidden_script = 'await shell("curl https://example.com");'
    res_forb = json.loads(
        asyncio.run(code_script({"code": forbidden_script, "allow_mutations": True}, _ctx(db)))
    )
    assert res_forb["ok"] is False
    assert "refused" in (res_forb["error"] or "").lower()


def test_code_script_approval_modes_and_auto_mutations(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    (tmp_path / "target.txt").write_text("before\n", encoding="utf-8")

    # 1. Plan mode refuses allow_mutations=True.
    _bind_session(db, tmp_path, session_id="s-plan", approval_mode="plan")
    plan_res = json.loads(
        asyncio.run(
            code_script(
                {"code": 'await write("x.txt", "1");', "allow_mutations": True},
                _ctx(db, session_id="s-plan"),
            )
        )
    )
    assert plan_res["code"] == "plan_mode"

    # 2. Ask mode delegates mutating scripts to prepare_review.
    _bind_session(db, tmp_path, session_id="s-ask", approval_mode="ask")
    reviewed: list[str] = []

    async def _fake_review(name: str, _args: JsonObject, _ctx_arg: ToolContext) -> str:
        reviewed.append(name)
        return json.dumps({"approval_id": "card-script-1"})

    ask_res = json.loads(
        asyncio.run(
            code_script(
                {"code": 'await write("x.txt", "1");', "allow_mutations": True},
                _ctx(db, session_id="s-ask", decision=DecisionContext(prepare_review=_fake_review)),
            )
        )
    )
    assert reviewed == ["CodeScript"]
    assert ask_res["approval_id"] == "card-script-1"

    # 3. Auto mode allows write + edit + mutating shell and sets mutated=True.
    _bind_session(db, tmp_path, session_id="s-auto", approval_mode="auto")
    mutate_script = """
    await write("created.txt", "hello world\\n");
    await edit("target.txt", { old_string: "before", new_string: "after" });
    return { done: true };
    """
    auto_res = json.loads(
        asyncio.run(
            code_script(
                {"code": mutate_script, "allow_mutations": True},
                _ctx(db, session_id="s-auto"),
            )
        )
    )
    assert auto_res["ok"] is True
    assert auto_res["mutated"] is True
    assert auto_res["tool_calls"] == 2
    assert (tmp_path / "created.txt").read_text(encoding="utf-8") == "hello world\n"
    assert (tmp_path / "target.txt").read_text(encoding="utf-8") == "after\n"


def test_code_script_timeout(db: sqlite3.Connection, tmp_path: Path) -> None:
    _bind_session(db, tmp_path, approval_mode="auto")
    res = json.loads(
        asyncio.run(
            code_script(
                {"code": "await new Promise(() => {});", "seconds": 1},
                _ctx(db),
            )
        )
    )
    assert res["ok"] is False
    assert res["timed_out"] is True
    assert "timed out" in (res["error"] or "").lower()


def test_code_script_shell_routes_through_build_shell_invocation(
    db: sqlite3.Connection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from atlas.tools import code_local_sandbox, code_script_exec

    _bind_session(db, tmp_path, approval_mode="auto")
    captured: list[tuple[Path, Path, str, bool, bool, str]] = []
    real_build = code_local_sandbox.build_shell_invocation

    def _spy_build(
        root: Path, work_dir: Path, command: str, *, unsandboxed: bool
    ) -> code_local_sandbox.SandboxPlan:
        plan = real_build(root, work_dir, command, unsandboxed=unsandboxed)
        captured.append((root, work_dir, command, unsandboxed, plan.sandboxed, plan.backend))
        return plan

    monkeypatch.setattr(code_script_exec, "build_shell_invocation", _spy_build)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-must-not-leak")

    script = """
    const out = await shell("echo hello-sandbox && env");
    return { exit_code: out.exit_code, sandboxed: out.sandboxed, output: out.output };
    """
    res = json.loads(asyncio.run(code_script({"code": script}, _ctx(db))))
    assert res["ok"] is True
    body = json.loads(res["output"])
    assert body["exit_code"] == 0
    assert "hello-sandbox" in body["output"]
    assert "sk-secret-must-not-leak" not in body["output"]

    assert len(captured) == 1
    _root, _work_dir, cmd, unsandboxed, sandboxed, backend = captured[0]
    assert cmd == "echo hello-sandbox && env"
    assert unsandboxed is False
    assert body["sandboxed"] is sandboxed
    if backend == "bwrap":
        assert sandboxed is True


def test_code_script_streams_live_progress_and_console_logs_via_emit_output(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    (tmp_path / "alpha.py").write_text("VALUE = 1\nVALUE = 2\n", encoding="utf-8")
    _bind_session(db, tmp_path, session_id="s-stream", approval_mode="auto")

    chunks: list[str] = []
    script = """
    console.log("phase-1-start");
    await tools.glob("*.py");
    await tools.read("alpha.py");
    await tools.grep("VALUE");
    await tools.shell("echo nested-shell-line");
    console.log("phase-2-done");
    return "ok";
    """
    res = json.loads(
        asyncio.run(
            code_script(
                {"code": script},
                _ctx(db, session_id="s-stream", run_state=RunContext(emit_output=chunks.append)),
            )
        )
    )
    assert res["ok"] is True
    combined = "".join(chunks)
    assert "phase-1-start" in combined
    assert "glob" in combined
    assert "read" in combined and "alpha.py" in combined
    assert "grep" in combined and "VALUE" in combined
    assert "shell" in combined and "nested-shell-line" in combined
    assert "phase-2-done" in combined
    assert combined.index("phase-1-start") < combined.index("alpha.py")
    assert combined.index("alpha.py") < combined.index("phase-2-done")


def test_code_script_streams_logs_even_before_timeout(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _bind_session(db, tmp_path, session_id="s-stream-timeout", approval_mode="auto")
    chunks: list[str] = []
    script = """
    console.log("before-hang");
    await new Promise(() => {});
    """
    res = json.loads(
        asyncio.run(
            code_script(
                {"code": script, "seconds": 1},
                _ctx(
                    db,
                    session_id="s-stream-timeout",
                    run_state=RunContext(emit_output=chunks.append),
                ),
            )
        )
    )
    assert res["ok"] is False
    assert res["timed_out"] is True
    assert "before-hang" in "".join(chunks)
    assert "before-hang" in res["output"]


def test_code_script_honors_session_grant_and_auto_mode_for_mutations(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    _bind_session(db, tmp_path, session_id="s-grant", approval_mode="ask")
    reviewed: list[str] = []

    async def _fake_review(name: str, _args: JsonObject, _ctx_arg: ToolContext) -> str:
        reviewed.append(name)
        return json.dumps({"approval_id": "card-grant-1"})

    review_decision = DecisionContext(prepare_review=_fake_review)

    # Without a session grant, ask mode requires review.
    blocked = json.loads(
        asyncio.run(
            code_script(
                {"code": 'await write("a.txt", "1");', "allow_mutations": True},
                _ctx(db, session_id="s-grant", decision=review_decision),
            )
        )
    )
    assert blocked["approval_id"] == "card-grant-1"
    assert reviewed == ["CodeScript"]
    assert not (tmp_path / "a.txt").exists()

    # With a session-scoped CodeScript grant, ask mode runs without popping another review card.
    code_sessions.grant_session_allow(db, "s-grant", "tool", "CodeScript", now=1_700_000_001.0)
    granted = json.loads(
        asyncio.run(
            code_script(
                {
                    "code": 'await write("a.txt", "granted\\n"); return "done";',
                    "allow_mutations": True,
                },
                _ctx(db, session_id="s-grant", decision=review_decision),
            )
        )
    )
    assert granted["ok"] is True
    assert granted["mutated"] is True
    assert reviewed == ["CodeScript"]
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "granted\n"

    # Auto mode runs without review even when prepare_review is wired.
    _bind_session(db, tmp_path, session_id="s-auto-review", approval_mode="auto")
    auto_res = json.loads(
        asyncio.run(
            code_script(
                {"code": 'await write("b.txt", "auto\\n"); return "ok";', "allow_mutations": True},
                _ctx(db, session_id="s-auto-review", decision=review_decision),
            )
        )
    )
    assert auto_res["ok"] is True
    assert reviewed == ["CodeScript"]
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "auto\n"

    # Plan mode refuses mutations even if a session grant exists.
    _bind_session(db, tmp_path, session_id="s-plan-grant", approval_mode="plan")
    code_sessions.grant_session_allow(db, "s-plan-grant", "tool", "CodeScript", now=1_700_000_002.0)
    plan_res = json.loads(
        asyncio.run(
            code_script(
                {"code": 'await write("c.txt", "nope");', "allow_mutations": True},
                _ctx(db, session_id="s-plan-grant", decision=review_decision),
            )
        )
    )
    assert plan_res["code"] == "plan_mode"
    assert not (tmp_path / "c.txt").exists()
