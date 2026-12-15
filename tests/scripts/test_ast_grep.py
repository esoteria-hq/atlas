"""Tests for Atlas's `ast-grep` structural lint rules and AST codemods."""

from __future__ import annotations

import shutil
from pathlib import Path

import check_ast_grep
import codemod

REPO = Path(__file__).resolve().parents[2]


def test_ast_grep_rule_self_tests_and_repo_scan_pass() -> None:
    tested = check_ast_grep.run_rule_tests(REPO)
    assert tested.returncode == 0, tested.stdout + tested.stderr
    scanned = check_ast_grep.run_scan(REPO)
    assert scanned.returncode == 0, scanned.stdout + scanned.stderr


def test_ast_grep_scan_catches_planted_python_and_tsx_violations(tmp_path: Path) -> None:
    shutil.copy2(REPO / "sgconfig.yml", tmp_path / "sgconfig.yml")
    shutil.copytree(REPO / "rules" / "ast-grep", tmp_path / "rules" / "ast-grep")
    py_bad = tmp_path / "atlas" / "bad.py"
    py_bad.parent.mkdir(parents=True)
    py_bad.write_text('import subprocess\nsubprocess.run("ls", shell=True)\n', encoding="utf-8")
    tsx_bad = tmp_path / "desktop" / "src" / "renderer" / "Bad.tsx"
    tsx_bad.parent.mkdir(parents=True)
    tsx_bad.write_text(
        "export const Bad = () => <div dangerouslySetInnerHTML={{ __html: 'x' }} />;\n",
        encoding="utf-8",
    )

    scanned = check_ast_grep.run_scan(tmp_path)
    output = scanned.stdout + scanned.stderr
    assert scanned.returncode != 0
    assert "py-no-subprocess-shell-true" in output
    assert "ts-no-dangerously-set-inner-html" in output


def test_ast_grep_enforces_lifecycle_sql_in_api_and_safety_rules_in_cloud_computer(
    tmp_path: Path,
) -> None:
    shutil.copy2(REPO / "sgconfig.yml", tmp_path / "sgconfig.yml")
    shutil.copytree(REPO / "rules" / "ast-grep", tmp_path / "rules" / "ast-grep")

    store_ok = tmp_path / "atlas" / "store" / "ok.py"
    store_ok.parent.mkdir(parents=True)
    store_ok.write_text("SQL = \"UPDATE tasks SET status='ready' WHERE id=?\"\n", encoding="utf-8")

    api_bad = tmp_path / "atlas" / "api" / "bad.py"
    api_bad.parent.mkdir(parents=True)
    api_bad.write_text("SQL = \"UPDATE tasks SET status='ready' WHERE id=?\"\n", encoding="utf-8")

    cc_bad = tmp_path / "cloud_computer" / "cloud_computer" / "bad.py"
    cc_bad.parent.mkdir(parents=True)
    cc_bad.write_text(
        'import pickle, subprocess\nsubprocess.run("ls", shell=True)\npickle.loads(b"")\n',
        encoding="utf-8",
    )

    scanned = check_ast_grep.run_scan(tmp_path)
    output = scanned.stdout + scanned.stderr
    assert scanned.returncode != 0
    assert "atlas/api/bad.py" in output
    assert "atlas/store/ok.py" not in output
    assert "py-no-direct-lifecycle-status-sql" in output
    assert "cloud_computer/cloud_computer/bad.py" in output
    assert "py-no-subprocess-shell-true" in output
    assert "py-no-unsafe-deserialization" in output


def test_codemod_applies_python_and_typescript_ast_rewrites(tmp_path: Path) -> None:
    recipes = codemod.list_codemods()
    assert "py-defusedxml-migrate" in recipes
    assert "ts-vi-waitfor-to-eventually" in recipes
    assert "ts-locale-en-us" in recipes
    assert "ts-strip-usememo" in recipes

    py_file = tmp_path / "sample.py"
    py_file.write_text("import xml.etree.ElementTree as ET\n", encoding="utf-8")
    res_py = codemod.run_codemod("py-defusedxml-migrate", [str(py_file)], apply=True, root=tmp_path)
    assert res_py.returncode == 0, res_py.stdout + res_py.stderr
    assert py_file.read_text(encoding="utf-8") == "import defusedxml.ElementTree as ET\n"

    tsx_file = tmp_path / "sample.test.tsx"
    tsx_file.write_text(
        "const a = useMemo(() => items.length, [items]);\n"
        "const d = now.toLocaleDateString();\n"
        "await vi.waitFor(() => expect(a).toBe(1));\n",
        encoding="utf-8",
    )
    for recipe in ("ts-strip-usememo", "ts-locale-en-us", "ts-vi-waitfor-to-eventually"):
        res = codemod.run_codemod(recipe, [str(tsx_file)], apply=True, root=tmp_path)
        assert res.returncode == 0, res.stdout + res.stderr

    rewritten = tsx_file.read_text(encoding="utf-8")
    assert "const a = items.length;" in rewritten
    assert 'now.toLocaleDateString("en-US")' in rewritten
    assert "await eventually(() => expect(a).toBe(1));" in rewritten
