"""Tests for diff-scoped AST mutation testing (`scripts/mutate_diff.py`)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from mutate_diff import (
    Mutant,
    generate_mutants,
    is_critical_path,
    mutate_files,
    run_mutant,
)


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_is_critical_path_matches_security_approval_vault_and_lifecycle_modules() -> None:
    assert is_critical_path("atlas/tools/action_decision/floor.py")
    assert is_critical_path("atlas/approvals/spend_approval.py")
    assert is_critical_path("atlas/store/lifecycles.py")
    assert is_critical_path("atlas/store/vault.py")
    assert is_critical_path("atlas/key_file.py")
    assert is_critical_path("atlas/vault_entries.py")
    assert not is_critical_path("atlas/cli.py")
    assert not is_critical_path("tests/approvals/test_floor.py")
    assert not is_critical_path("atlas/approvals/__init__.py")


def test_generate_mutants_targets_only_changed_lines_and_skips_annotations_and_docstrings() -> None:
    source = (
        '"""Docstring with True == False."""\n'
        "from typing import TYPE_CHECKING\n"
        "if TYPE_CHECKING:\n"
        "    FLAG = True\n"
        "def allow(amount: int, limit: int, ok: bool) -> bool:\n"
        "    if amount <= limit and ok:\n"
        "        return True\n"
        "    return False\n"
    )
    all_mutants = generate_mutants("atlas/approvals/sample.py", source)
    assert all(m.lineno >= 6 for m in all_mutants)
    operators = {m.operator for m in all_mutants}
    assert "cmp" in operators
    assert "boolop" in operators
    assert "bool" in operators

    scoped = generate_mutants("atlas/approvals/sample.py", source, lines={6})
    assert scoped
    assert {m.lineno for m in scoped} == {6}


def test_run_mutant_kills_tested_bug_and_reports_untested_survivor_without_touching_tree(
    tmp_path: Path,
) -> None:
    source = (
        "def allowed(amount: int, limit: int) -> bool:\n"
        "    return amount <= limit\n"
        "\n"
        "def untested_guard(flag: bool) -> bool:\n"
        "    return not flag\n"
    )
    module_path = _write(tmp_path, "atlas/approvals/demo.py", source)
    _write(tmp_path, "atlas/__init__.py", "")
    _write(tmp_path, "atlas/approvals/__init__.py", "")
    test_path = _write(
        tmp_path,
        "tests/test_demo.py",
        "from atlas.approvals.demo import allowed\n"
        "def test_limit_boundary() -> None:\n"
        "    assert allowed(5, 5) is True\n"
        "    assert allowed(6, 5) is False\n",
    )

    mutants = generate_mutants("atlas/approvals/demo.py", source)
    by_line: dict[int, list[Mutant]] = {}
    for mutant in mutants:
        by_line.setdefault(mutant.lineno, []).append(mutant)

    boundary_mutant = by_line[2][0]
    killed = run_mutant(
        tmp_path, boundary_mutant, [test_path.relative_to(tmp_path).as_posix()], timeout_s=30.0
    )
    assert killed.outcome == "killed", killed.detail

    survivor_mutant = by_line[5][0]
    survived = run_mutant(
        tmp_path, survivor_mutant, [test_path.relative_to(tmp_path).as_posix()], timeout_s=30.0
    )
    assert survived.outcome == "survived", survived.detail
    assert module_path.read_text(encoding="utf-8") == source


def test_mutate_files_uses_git_diff_lines_and_reports_counts(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    _write(tmp_path, "atlas/__init__.py", "")
    _write(tmp_path, "atlas/approvals/__init__.py", "")
    _write(
        tmp_path,
        "atlas/approvals/rule.py",
        "def keep_old(x: int) -> bool:\n    return x == 1\n",
    )
    _write(
        tmp_path,
        "tests/test_rule.py",
        "from atlas.approvals.rule import keep_new\n"
        "def test_new() -> None:\n"
        "    assert keep_new(10) is True\n"
        "    assert keep_new(11) is False\n",
    )
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    base = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=tmp_path, check=True, capture_output=True, text=True
    ).stdout.strip()

    _write(
        tmp_path,
        "atlas/approvals/rule.py",
        "def keep_old(x: int) -> bool:\n"
        "    return x == 1\n"
        "\n"
        "def keep_new(x: int) -> bool:\n"
        "    return x <= 10\n",
    )

    report = mutate_files(
        tmp_path,
        base=base,
        files=None,
        max_mutants=20,
        max_tests=10,
        timeout_s=30.0,
        workers=2,
    )
    assert report.files == ("atlas/approvals/rule.py",)
    assert report.total >= 1
    assert report.killed == report.total
    assert report.survived == ()
