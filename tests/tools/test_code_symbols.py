from __future__ import annotations

import asyncio
import json
import os
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import atlas.tools
from atlas.harness.code_prompt import CodePromptInput, build_code_prompt
from atlas.harness.code_step_detail import extract_code_detail
from atlas.memory.store import MemoryStore
from atlas.store import code_sessions, sessions
from atlas.store.code_sessions import CodeSession
from atlas.store.db import connect
from atlas.tools import code_symbols as code_symbols_module
from atlas.tools.acts import acts
from atlas.tools.code_symbols import code_symbols, extract_file_symbols
from atlas.tools.declarations import from_others, namespace_of, registered_names
from atlas.tools.registry import subagent_manifest
from atlas.tools.step_words import step_words
from atlas.tools.tool_context import ToolContext
from atlas.tools.toolsets import TOOLSETS

assert atlas.tools


@pytest.fixture
def db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _bind_session(
    db: sqlite3.Connection,
    workspace: Path,
    *,
    session_id: str = "s-symbols",
    device_id: str | None = None,
) -> ToolContext:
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
            device_id=device_id,
            approval_mode="auto",
            updated_at=1_700_000_000.0,
        ),
    )
    return ToolContext(session_id=session_id, memory=MemoryStore(), database=db)


def _call(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    return json.loads(asyncio.run(code_symbols(args, ctx)))


def test_registration_governance_step_words_detail_and_prompt() -> None:
    assert "CodeSymbols" in registered_names()
    assert "CodeSymbols" in TOOLSETS["code"]
    assert namespace_of("CodeSymbols") == "atlas"
    assert from_others("CodeSymbols") is True
    assert not acts("CodeSymbols", {})

    for subagent_type in ("executor", "knowledgeWork", "computerUse"):
        manifest = subagent_manifest(subagent_type)
        assert "CodeSymbols" not in manifest.gives
        assert manifest.reason("CodeSymbols")

    outline_words = step_words("CodeSymbols", {"action": "outline", "path": "app.py"})
    assert outline_words.doing == "Reading outline of app.py"
    assert outline_words.did == "Read outline of app.py"

    find_words = step_words("CodeSymbols", {"action": "find", "query": "Foo"})
    assert find_words.doing == "Finding symbol Foo"
    assert find_words.did == "Found symbol Foo"

    ref_words = step_words("CodeSymbols", {"action": "references", "query": "Foo"})
    assert ref_words.doing == "Finding references to Foo"
    assert ref_words.did == "Found references to Foo"

    default_words = step_words("CodeSymbols", {})
    assert default_words.doing == "Searching workspace symbols"
    assert default_words.did == "Searched workspace symbols"

    assert extract_code_detail(
        "CodeSymbols", json.dumps({"action": "find", "symbols": [], "total": 7, "truncated": False})
    ) == {"kind": "search", "match_count": 7}

    started = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
    prompt_with = build_code_prompt(
        CodePromptInput(started_at=started, zone=None, tool_names=TOOLSETS["code"])
    )
    assert "CodeSymbols" in prompt_with

    prompt_without = build_code_prompt(
        CodePromptInput(started_at=started, zone=None, tool_names=("CodeRead", "CodeGrep"))
    )
    assert "CodeSymbols" not in prompt_without


def test_python_outline_accuracy_and_filtering(db: sqlite3.Connection, tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "service.py").write_text(
        "\n".join(
            [
                "from __future__ import annotations",
                "",
                "MAX_RETRIES: int = 3",
                "type UserId = str",
                "",
                "class AuthService(BaseService):",
                "    def login(self, user: UserId) -> bool:",
                "        def normalize(raw: str) -> str:",
                "            return raw.strip()",
                "        return bool(normalize(user))",
                "",
                "    async def refresh(self, token: str) -> str:",
                "        return token",
                "",
                "def build_service() -> AuthService:",
                "    return AuthService()",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    ctx = _bind_session(db, workspace)

    out = _call({"action": "outline", "path": "service.py"}, ctx)
    assert out["action"] == "outline"
    assert out["path"] == "service.py"
    assert out["language"] == "python"
    assert out["truncated"] is False
    assert out["total"] == 7

    by_name = {item["name"]: item for item in out["symbols"]}
    assert by_name["MAX_RETRIES"]["kind"] == "const"
    assert by_name["MAX_RETRIES"]["line"] == 3
    assert by_name["UserId"]["kind"] == "type"
    assert by_name["UserId"]["line"] == 4
    assert by_name["AuthService"]["kind"] == "class"
    assert by_name["AuthService"]["line"] == 6
    assert by_name["AuthService"]["end_line"] == 13
    assert by_name["AuthService"]["signature"] == "class AuthService(BaseService)"
    assert by_name["login"]["kind"] == "method"
    assert by_name["login"]["parent"] == "AuthService"
    assert by_name["login"]["line"] == 7
    assert by_name["login"]["end_line"] == 10
    assert by_name["normalize"]["kind"] == "function"
    assert by_name["normalize"]["parent"] == "AuthService.login"
    assert by_name["refresh"]["kind"] == "method"
    assert by_name["refresh"]["signature"] == "async def refresh(self, token: str) -> str"
    assert by_name["build_service"]["kind"] == "function"
    assert by_name["build_service"]["line"] == 15
    assert by_name["build_service"]["end_line"] == 16

    only_methods = _call({"action": "outline", "path": "service.py", "kind": "method"}, ctx)
    assert only_methods["total"] == 2
    assert [item["name"] for item in only_methods["symbols"]] == ["login", "refresh"]

    capped = _call({"action": "outline", "path": "service.py", "max_results": 2}, ctx)
    assert capped["total"] == 7
    assert capped["truncated"] is True
    assert len(capped["symbols"]) == 2


def test_ts_go_rust_outlines(db: sqlite3.Connection, tmp_path: Path) -> None:
    workspace = tmp_path / "polyglot_a"
    workspace.mkdir()
    (workspace / "widget.tsx").write_text(
        "\n".join(
            [
                "// class CommentedOut {}",
                "export interface WidgetProps {",
                "  label: string;",
                "}",
                "export type WidgetId = string;",
                "export enum WidgetMode {",
                "  Compact,",
                "}",
                "export const DEFAULT_TITLE = '{ not a brace }';",
                "export const renderBadge = (id: WidgetId) => {",
                "  return id;",
                "};",
                "export class WidgetController {",
                "  async load(id: string): Promise<void> {",
                "    if (id) {",
                "      return;",
                "    }",
                "  }",
                "}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (workspace / "server.go").write_text(
        "package main\ntype Handler struct {\n    Port int\n}\n"
        "func (h *Handler) Serve() {\n}\n"
        "func NewHandler() *Handler {\n    return &Handler{}\n}\n",
        encoding="utf-8",
    )
    (workspace / "engine.rs").write_text(
        "pub struct Engine {\n    pub id: u32,\n}\n"
        "impl Engine {\n    pub fn run(&self) {\n    }\n}\n"
        "pub fn boot() {}\n",
        encoding="utf-8",
    )
    ctx = _bind_session(db, workspace)

    ts_out = _call({"action": "outline", "path": "widget.tsx"}, ctx)
    ts_map = {item["name"]: item for item in ts_out["symbols"]}
    assert "CommentedOut" not in ts_map
    assert "if" not in ts_map
    assert ts_map["WidgetProps"]["kind"] == "interface"
    assert ts_map["WidgetProps"]["end_line"] == 4
    assert ts_map["WidgetId"]["kind"] == "type"
    assert ts_map["WidgetMode"]["kind"] == "enum"
    assert ts_map["DEFAULT_TITLE"]["kind"] == "const"
    assert ts_map["renderBadge"]["kind"] == "function"
    assert ts_map["WidgetController"]["kind"] == "class"
    assert ts_map["WidgetController"]["end_line"] == 19
    assert ts_map["load"]["kind"] == "method"
    assert ts_map["load"]["parent"] == "WidgetController"
    assert ts_map["load"]["end_line"] == 18

    go_out = _call({"action": "outline", "path": "server.go"}, ctx)
    assert [(s["name"], s["kind"]) for s in go_out["symbols"]] == [
        ("Handler", "struct"),
        ("Serve", "method"),
        ("NewHandler", "function"),
    ]

    rs_out = _call({"action": "outline", "path": "engine.rs"}, ctx)
    assert [(s["name"], s["kind"]) for s in rs_out["symbols"]] == [
        ("Engine", "struct"),
        ("Engine", "impl"),
        ("run", "method"),
        ("boot", "function"),
    ]


def test_swift_java_cpp_outlines(db: sqlite3.Connection, tmp_path: Path) -> None:
    workspace = tmp_path / "polyglot_b"
    workspace.mkdir()
    (workspace / "app.swift").write_text(
        "public protocol Runner {\n    func start()\n}\n"
        "public struct AppRunner {\n    func start() {\n    }\n}\n",
        encoding="utf-8",
    )
    (workspace / "App.java").write_text(
        "public class App {\n    public static void main(String[] args) {\n    }\n}\n",
        encoding="utf-8",
    )
    (workspace / "math.cpp").write_text(
        "class Vector2 {\npublic:\n    float length() const {\n        return 0.0f;\n"
        "    }\n};\nint add(int a, int b) {\n    return a + b;\n}\n",
        encoding="utf-8",
    )
    ctx = _bind_session(db, workspace)

    swift_out = _call({"action": "outline", "path": "app.swift"}, ctx)
    assert [(s["name"], s["kind"]) for s in swift_out["symbols"]] == [
        ("Runner", "interface"),
        ("start", "method"),
        ("AppRunner", "struct"),
        ("start", "method"),
    ]

    java_out = _call({"action": "outline", "path": "App.java"}, ctx)
    assert [(s["name"], s["kind"]) for s in java_out["symbols"]] == [
        ("App", "class"),
        ("main", "method"),
    ]

    cpp_out = _call({"action": "outline", "path": "math.cpp"}, ctx)
    assert [(s["name"], s["kind"]) for s in cpp_out["symbols"]] == [
        ("Vector2", "class"),
        ("length", "method"),
        ("add", "function"),
    ]


def test_find_ranking_skip_dirs_and_glob_scope(db: sqlite3.Connection, tmp_path: Path) -> None:
    workspace = tmp_path / "search_repo"
    workspace.mkdir()
    (workspace / "src").mkdir()
    (workspace / "src" / "a.py").write_text(
        "def compute_score():\n    return 1\n\n"
        "def score():\n    return 2\n\n"
        "def score_delta():\n    return 3\n",
        encoding="utf-8",
    )
    (workspace / "src" / "b.ts").write_text(
        "export class Score {}\nexport function scoreSummary() { return 0; }\n",
        encoding="utf-8",
    )
    for ignored in ("node_modules", ".venv", "dist", "build", ".verify"):
        folder = workspace / ignored
        folder.mkdir()
        (folder / "noise.py").write_text("def score():\n    return 999\n", encoding="utf-8")
    (workspace / "src" / "binary.py").write_bytes(b"\x00\x01def score(): pass\n")
    (workspace / "src" / "huge.py").write_text(
        "def score(): pass\n" + ("#" * 600_000), encoding="utf-8"
    )

    ctx = _bind_session(db, workspace)

    found = _call({"action": "find", "query": "score"}, ctx)
    names = [item["name"] for item in found["symbols"]]
    paths = [item["path"] for item in found["symbols"]]
    assert all(p.startswith("src/") and p not in {"src/binary.py", "src/huge.py"} for p in paths)
    assert names[0] == "score"
    assert names[1] == "Score"
    assert set(names[2:4]) == {"score_delta", "scoreSummary"}
    assert names[-1] == "compute_score"

    ts_only = _call({"action": "find", "query": "score", "path": "**/*.ts", "kind": "class"}, ctx)
    assert ts_only["total"] == 1
    assert ts_only["symbols"][0]["name"] == "Score"
    assert ts_only["symbols"][0]["path"] == "src/b.ts"


def test_references_marks_definitions_with_rg_and_python_fallback(
    db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ref_repo"
    workspace.mkdir()
    (workspace / "defs.py").write_text(
        "class Token:\n    pass\n\nclass TokenStore:\n    pass\n",
        encoding="utf-8",
    )
    (workspace / "uses.py").write_text(
        "from defs import Token, TokenStore\n\ndef make() -> Token:\n    return Token()\n",
        encoding="utf-8",
    )
    (workspace / "node_modules").mkdir()
    (workspace / "node_modules" / "skip.py").write_text("Token = 1\n", encoding="utf-8")

    ctx = _bind_session(db, workspace)

    with_rg = _call({"action": "references", "query": "Token"}, ctx)
    assert with_rg["total"] == 4
    refs_rg: list[dict[str, Any]] = with_rg["references"]
    assert any(
        r["path"] == "defs.py" and r["line"] == 1 and r["is_definition"] is True for r in refs_rg
    )
    assert all(r["path"] != "node_modules/skip.py" for r in refs_rg)
    assert all("TokenStore" not in r["text"] or "Token," in r["text"] for r in refs_rg)
    assert sum(1 for r in refs_rg if r["is_definition"]) == 1

    def _no_rg(_name: str) -> None:
        return None

    monkeypatch.setattr(shutil, "which", _no_rg)
    with_py = _call({"action": "references", "query": "Token"}, ctx)
    assert with_py["references"] == with_rg["references"]
    assert with_py["total"] == with_rg["total"]


def test_workspace_boundary_remote_and_validation_errors(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    workspace = tmp_path / "safe_repo"
    workspace.mkdir()
    outside = tmp_path / "outside.py"
    outside.write_text("def secret_fn():\n    return 42\n", encoding="utf-8")
    (workspace / "escape.py").symlink_to(outside)
    (workspace / "broken.py").write_text("def broken(:\n", encoding="utf-8")
    (workspace / "readme.txt").write_text("hello\n", encoding="utf-8")

    ctx = _bind_session(db, workspace)

    assert (
        _call({"action": "outline", "path": "../outside.py"}, ctx)["code"] == "workspace_boundary"
    )
    assert _call({"action": "outline", "path": "escape.py"}, ctx)["code"] == "workspace_boundary"
    assert (
        _call({"action": "find", "query": "secret_fn", "path": "../*.py"}, ctx)["code"]
        == "workspace_boundary"
    )
    assert (
        _call({"action": "references", "query": "secret_fn", "path": "../outside.py"}, ctx)["code"]
        == "workspace_boundary"
    )

    find_all = _call({"action": "find", "query": "secret_fn"}, ctx)
    assert find_all["total"] == 0

    refs_all = _call({"action": "references", "query": "secret_fn"}, ctx)
    assert refs_all["total"] == 0

    assert _call({"action": "outline", "path": "broken.py"}, ctx)["code"] == "syntax_error"
    assert "Unsupported language" in str(
        _call({"action": "outline", "path": "readme.txt"}, ctx)["error"]
    )
    assert "path is required" in str(_call({"action": "outline"}, ctx)["error"])
    assert "query is required" in str(_call({"action": "find"}, ctx)["error"])
    assert "Unknown action" in str(_call({"action": "bogus"}, ctx)["error"])
    assert "Unsupported symbol kind" in str(
        _call({"action": "find", "query": "x", "kind": "bogus"}, ctx)["error"]
    )

    unbound = ToolContext(session_id="missing", memory=MemoryStore(), database=db)
    assert _call({"action": "find", "query": "x"}, unbound)["code"] == "no_workspace"

    remote_ctx = _bind_session(db, workspace, session_id="s-remote", device_id="mac-1")
    assert _call({"action": "find", "query": "x"}, remote_ctx)["code"] == "unsupported_remote"


def test_find_counts_only_source_files_toward_its_limit(
    db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atlas.tools.code_symbols._MAX_SCAN_FILES", 2)
    workspace = tmp_path / "documented"
    (workspace / "docs").mkdir(parents=True)
    for page in range(3):
        (workspace / "docs" / f"{page}.md").write_text("notes\n", encoding="utf-8")
    for module in ("a", "b", "c"):
        (workspace / f"z{module}").mkdir()
        (workspace / f"z{module}" / "mod.py").write_text("def handler(): ...\n", encoding="utf-8")
    ctx = _bind_session(db, workspace)

    found = _call({"action": "find", "query": "handler"}, ctx)

    assert [item["path"] for item in found["symbols"]] == ["za/mod.py", "zb/mod.py"]


def test_find_parses_only_files_that_hold_the_name(
    db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "sparse"
    workspace.mkdir()
    (workspace / "hit.py").write_text("class Store:\n    def save(self): ...\n", encoding="utf-8")
    (workspace / "half.py").write_text("class Store: ...\n", encoding="utf-8")
    (workspace / "miss.ts").write_text("export class Widget {}\n", encoding="utf-8")
    ctx = _bind_session(db, workspace)
    parsed: list[str] = []

    def recorded(source: str, rel_path: str) -> list[code_symbols_module.SymbolInfo]:
        parsed.append(rel_path)
        return extract_file_symbols(source, rel_path)

    monkeypatch.setattr(code_symbols_module, "extract_file_symbols", recorded)

    assert _call({"action": "find", "query": "Store.save"}, ctx)["total"] == 1
    assert parsed == ["hit.py"]


@pytest.mark.parametrize(
    ("filename", "source", "query", "name"),
    [
        ("ligature.py", "def \ufb01nd_user(): ...\n", "find_user", "find_user"),
        ("fullwidth.py", "class Ａccount: ...\n", "account", "Account"),
        ("kelvin.go", "func to\u212aelvin() {\n}\n", "tokelvin", "to\u212aelvin"),
        ("accent.py", "def café_menu(): ...\n", "CAFÉ", "café_menu"),
        ("comment.ts", "export class Load/* the */Queue {\n}\n", "loadqueue", "LoadQueue"),
        (
            "sigma.ts",
            "export class A\u03a3/* the */\u0391 {\n}\n",
            "A\u03a3\u0391",
            "A\u03a3\u0391",
        ),
        ("strings.go", 'func Read""``Line() {\n}\n', "readline", "ReadLine"),
        ("nested.swift", "extension Outer.Inner {\n}\n", "outer.inner", "Outer.Inner"),
        ("method.cpp", "void Vec::/* fast */norm() {\n}\n", "vec::norm", "Vec::norm"),
    ],
)
def test_find_matches_names_the_source_spells_another_way(
    db: sqlite3.Connection, tmp_path: Path, filename: str, source: str, query: str, name: str
) -> None:
    workspace = tmp_path / "spelled"
    workspace.mkdir()
    (workspace / filename).write_text(source, encoding="utf-8")
    ctx = _bind_session(db, workspace)

    found = _call({"action": "find", "query": query}, ctx)

    assert [item["name"] for item in found["symbols"]] == [name]


def test_find_follows_file_links_only_inside_the_workspace(
    db: sqlite3.Connection, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("def target(): ...\n", encoding="utf-8")
    workspace = tmp_path / "linked"
    (workspace / "node_modules").mkdir(parents=True)
    (workspace / "src").mkdir()
    (workspace / "node_modules" / "dep.py").write_text("def target(): ...\n", encoding="utf-8")
    (workspace / "src" / "real.py").write_text("def target(): ...\n", encoding="utf-8")
    links = {
        "alias.txt": workspace / "src" / "real.py",
        "dep.py": workspace / "node_modules" / "dep.py",
        "file_out.py": outside / "secret.py",
        "folder_in": workspace / "src",
        "folder_out": outside,
        "up": workspace,
        "gone.py": workspace / "missing.py",
    }
    for name, to in links.items():
        (workspace / name).symlink_to(to)
    if hasattr(os, "mkfifo"):
        os.mkfifo(workspace / "pipe.py")
    ctx = _bind_session(db, workspace)

    found = _call({"action": "find", "query": "target"}, ctx)

    assert [item["path"] for item in found["symbols"]] == [
        "node_modules/dep.py",
        "src/real.py",
        "src/real.py",
    ]


def test_find_reads_nothing_through_a_folder_swapped_for_a_link_during_the_walk(
    db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("def target(): ...\n", encoding="utf-8")
    workspace = tmp_path / "swapped"
    (workspace / "src").mkdir(parents=True)
    ctx = _bind_session(db, workspace)
    real_walk = os.walk

    def swapping_walk(top: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        for folder, folders, files in real_walk(top):
            yield folder, folders, files
            if Path(folder) == workspace:
                (workspace / "src").rmdir()
                (workspace / "src").symlink_to(outside)
                yield from real_walk(workspace / "src")

    with monkeypatch.context() as walking:
        walking.setattr(os, "walk", swapping_walk)
        assert _call({"action": "find", "query": "target"}, ctx)["total"] == 0
