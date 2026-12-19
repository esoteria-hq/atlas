from __future__ import annotations

import asyncio
import json
import shutil
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from atlas.api.contracts.events import CodeEditDetail, CodeWriteDetail
from atlas.harness.code_step_detail import extract_code_detail
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, sessions
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.tools import code_diagnostics
from atlas.tools.code_diagnostics import collect_file_diagnostics, format_diagnostics_for_model
from atlas.tools.code_tools import code_edit, code_write
from atlas.tools.tool_context import (
    ActionContext,
    DecisionContext,
    ServiceContext,
    ToolContext,
)


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _bind_and_ctx(db: sqlite3.Connection, workspace: Path) -> ToolContext:
    session_id = "s-diag"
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
            approval_mode="auto",
            updated_at=1_700_000_000.0,
        ),
    )
    return ToolContext(
        session_id=session_id,
        memory=MemoryStore(),
        database=db,
        services=ServiceContext(),
        decision=DecisionContext(),
        action=ActionContext(),
    )


def test_python_syntax_error_reports_python_ast_diagnostic(tmp_path: Path) -> None:
    target = tmp_path / "pkg" / "broken.py"
    target.parent.mkdir(parents=True)
    target.write_text("def broken(:\n    pass\n", encoding="utf-8")

    diags = collect_file_diagnostics(tmp_path, target)
    assert len(diags) == 1
    diag = diags[0]
    assert diag["file"] == "pkg/broken.py"
    assert diag["line"] == 1
    assert diag["severity"] == "error"
    assert diag["source"] == "python-ast"
    assert diag["message"]


def test_python_valid_syntax_reports_ruff_findings(tmp_path: Path) -> None:
    if shutil.which("ruff") is None:
        pytest.skip("ruff not installed")
    target = tmp_path / "unused.py"
    target.write_text("import os\n\nx = 1\n", encoding="utf-8")

    diags = collect_file_diagnostics(tmp_path, target)
    assert len(diags) >= 1
    assert any(d["source"] == "ruff" and "F401" in d["message"] for d in diags)
    assert all(d["file"] == "unused.py" for d in diags)


def test_invalid_json_and_yaml_diagnostics(tmp_path: Path) -> None:
    bad_json = tmp_path / "config.json"
    bad_json.write_text('{"a": 1,}\n', encoding="utf-8")
    json_diags = collect_file_diagnostics(tmp_path, bad_json)
    assert len(json_diags) == 1
    assert json_diags[0]["file"] == "config.json"
    assert json_diags[0]["severity"] == "error"
    assert json_diags[0]["source"] == "json"

    bad_yaml = tmp_path / "config.yaml"
    bad_yaml.write_text("key: [unclosed\n", encoding="utf-8")
    yaml_diags = collect_file_diagnostics(tmp_path, bad_yaml)
    assert len(yaml_diags) == 1
    assert yaml_diags[0]["file"] == "config.yaml"
    assert yaml_diags[0]["severity"] == "error"
    assert yaml_diags[0]["source"] == "yaml"


def test_invalid_js_reports_node_diagnostic(tmp_path: Path) -> None:
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    bad_js = tmp_path / "app.js"
    bad_js.write_text("const x = 1;\nconst y = ;\n", encoding="utf-8")

    diags = collect_file_diagnostics(tmp_path, bad_js)
    assert len(diags) == 1
    assert diags[0]["file"] == "app.js"
    assert diags[0]["line"] == 2
    assert diags[0]["severity"] == "error"
    assert diags[0]["source"] == "node"


def test_clean_files_and_unknown_extensions_return_empty(tmp_path: Path) -> None:
    clean_py = tmp_path / "ok.py"
    clean_py.write_text("VALUE = 42\n", encoding="utf-8")
    clean_json = tmp_path / "ok.json"
    clean_json.write_text('{"ok": true}\n', encoding="utf-8")
    clean_yaml = tmp_path / "ok.yml"
    clean_yaml.write_text("ok: true\n", encoding="utf-8")
    notes = tmp_path / "notes.md"
    notes.write_text("# Notes\n", encoding="utf-8")

    assert collect_file_diagnostics(tmp_path, clean_py) == []
    assert collect_file_diagnostics(tmp_path, clean_json) == []
    assert collect_file_diagnostics(tmp_path, clean_yaml) == []
    assert collect_file_diagnostics(tmp_path, notes) == []
    assert format_diagnostics_for_model([]) == ""


def test_timeout_never_crashes_diagnostics(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "slow.py"
    target.write_text("VALUE = 1\n", encoding="utf-8")

    def _raise_timeout(*_args: object, **_kwargs: object) -> object:
        raise subprocess.TimeoutExpired(cmd=["ruff"], timeout=0.1)

    def _fake_which(_name: str) -> str:
        return "/usr/bin/ruff"

    monkeypatch.setattr(code_diagnostics.shutil, "which", _fake_which)
    monkeypatch.setattr(code_diagnostics.subprocess, "run", _raise_timeout)

    assert collect_file_diagnostics(tmp_path, target, timeout_seconds=0.1) == []


def test_code_write_and_code_edit_surface_diagnostics_in_output_and_step_detail(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    context = _bind_and_ctx(db, tmp_path)

    raw_write = asyncio.run(
        code_write({"path": "broken.py", "content": "def oops(:\n    return 1\n"}, context)
    )
    write_payload = json.loads(raw_write)
    assert len(write_payload["diagnostics"]) == 1
    assert write_payload["diagnostics"][0]["source"] == "python-ast"
    assert "Diagnostics (1):" in write_payload["diagnostics_summary"]
    assert "broken.py:1:" in write_payload["diagnostics_summary"]

    write_detail_raw = extract_code_detail("CodeWrite", raw_write)
    assert write_detail_raw is not None
    write_detail = CodeWriteDetail.model_validate(write_detail_raw)
    assert len(write_detail.diagnostics) == 1
    assert write_detail.diagnostics[0].file == "broken.py"
    assert write_detail.diagnostics[0].source == "python-ast"

    raw_fix = asyncio.run(
        code_edit(
            {"path": "broken.py", "old_string": "def oops(:", "new_string": "def ok():"},
            context,
        )
    )
    fix_payload = json.loads(raw_fix)
    assert fix_payload["diagnostics"] == []
    assert "diagnostics_summary" not in fix_payload

    fix_detail_raw = extract_code_detail("CodeEdit", raw_fix)
    assert fix_detail_raw is not None
    fix_detail = CodeEditDetail.model_validate(fix_detail_raw)
    assert fix_detail.diagnostics == []

    raw_break = asyncio.run(
        code_edit(
            {"path": "broken.py", "old_string": "def ok():", "new_string": "def bad(x=):"},
            context,
        )
    )
    break_payload = json.loads(raw_break)
    assert len(break_payload["diagnostics"]) == 1
    assert "Diagnostics (1):" in break_payload["diagnostics_summary"]

    break_detail_raw = extract_code_detail("CodeEdit", raw_break)
    assert break_detail_raw is not None
    break_detail = CodeEditDetail.model_validate(break_detail_raw)
    assert len(break_detail.diagnostics) == 1
    assert break_detail.diagnostics[0].source == "python-ast"
