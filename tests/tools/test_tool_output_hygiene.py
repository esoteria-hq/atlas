"""Tests for tool-output hygiene and recurring-error fixes."""

import asyncio
import json
from contextlib import closing
from pathlib import Path

from atlas.harness.prompt_text import FINDING_TOOLS
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.tools import code_local_shell
from atlas.tools.code_local_exec import DEFAULT_SPILL_CHARS
from atlas.tools.code_tools import code_edit
from atlas.tools.discovery import GET_DYNAMIC_TOOLS, SCHEMAS
from atlas.tools.registry import ToolContext
from atlas.tools.shell import _clean_output


def test_nonexistent_atlas_data_namespace_removed_from_discovery_and_prompt() -> None:
    assert "atlas-data" not in FINDING_TOOLS
    assert "atlas-data" not in str(SCHEMAS[GET_DYNAMIC_TOOLS]["description"])


def test_strip_ansi_removes_sgr_and_osc_escapes() -> None:
    colored = "\x1b[32mPASS\x1b[0m \x1b]8;;https://example.com\x07link\x1b]8;;\x07"
    assert code_local_shell.strip_ansi(colored) == "PASS link"
    assert _clean_output(colored) == "PASS link"


def test_stop_shell_spills_large_output_and_strips_ansi(tmp_path: Path) -> None:
    script = tmp_path / "emit.py"
    script.write_text(
        f"import sys, time\n"
        f'sys.stdout.write("\\x1b[31m" + "x" * {DEFAULT_SPILL_CHARS + 5_000} + "\\x1b[0m")\n'
        f"sys.stdout.flush()\n"
        f"time.sleep(30)\n",
        encoding="utf-8",
    )

    async def run() -> dict[str, object]:
        res = await code_local_shell.run_shell(
            tmp_path,
            f"python3 {script}",
            code_local_shell.ShellRunOptions(background=True, seconds=0.5, unsandboxed=True),
        )
        assert res["running"] is True
        job_id = str(res["job_id"])
        return await code_local_shell.stop_shell(job_id)

    stopped = asyncio.run(run())
    assert stopped["stopped"] is True
    assert stopped["truncated"] is True
    assert stopped["spilled_path"] is not None
    assert "\x1b[" not in str(stopped["output"])


def test_hashline_mismatch_does_not_duplicate_snippets_in_error_text(
    isolated_home: Path, tmp_path: Path
) -> None:
    target = tmp_path / "sample.py"
    target.write_text("a = 1\nb = 2\n", encoding="utf-8")
    with closing(connect()) as db:
        create_session(db, "s-hash", source="chat", model="gpt-6-luna", now=1.0, surface="code")
        code_sessions.upsert(
            db,
            CodeSession(
                session_id="s-hash",
                workspace_root=str(tmp_path),
                approval_mode="auto",
                updated_at=1.0,
            ),
        )
        context = ToolContext(database=db, session_id="s-hash", memory=MemoryStore())
        out = json.loads(
            asyncio.run(
                code_edit(
                    {
                        "path": "sample.py",
                        "edits": [{"op": "replace", "start_ref": "2:00", "content": "b = 9"}],
                    },
                    context,
                )
            )
        )
    assert out["code"] == "hashline_mismatch"
    assert "b = 2" in out["snippets"]
    assert "b = 2" not in out["error"]
