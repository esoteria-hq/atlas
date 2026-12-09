"""Diff-scoped AST mutation testing for Atlas's security, approval, vault, and lifecycle code.

Generates high-signal AST mutations only on changed lines (or explicit `--files`) inside critical
modules, runs each mutant against its import-selected pytest files using an isolated `sys.meta_path`
overlay so the working tree is never modified, and reports surviving mutants.
"""

from __future__ import annotations

import argparse
import ast
import copy
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

import check_changes
import selected_tests

ROOT = Path(__file__).resolve().parent.parent

CRITICAL_PREFIXES = (
    "atlas/tools/action_decision/",
    "atlas/approvals/",
    "atlas/store/lifecycle",
    "atlas/store/money_lifecycles.py",
    "atlas/store/campaign_lifecycles.py",
    "atlas/store/chat_lifecycles.py",
    "atlas/store/proactive_lifecycles.py",
    "atlas/store/approvals.py",
    "atlas/store/vault.py",
    "atlas/store/action_permissions.py",
    "atlas/store/allowances.py",
    "atlas/store/atlas_balance.py",
    "atlas/vault_",
    "atlas/key_file.py",
    "atlas/bearer.py",
    "atlas/local_secrets.py",
    "atlas/authority.py",
    "atlas/text_security.py",
    "atlas/skills/security.py",
    "atlas/credential_values.py",
    "atlas/credential_privacy.py",
)

type Outcome = Literal["killed", "survived", "timeout", "error"]

_CMP_FLIPS: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}

_SITECUSTOMIZE = """\
import importlib.abc
import importlib.util
import os
import sys

_TARGET = os.environ.get("ATLAS_MUTANT_MODULE", "")
_FILE = os.environ.get("ATLAS_MUTANT_FILE", "")


class _MutantFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname != _TARGET or not _FILE:
            return None
        return importlib.util.spec_from_file_location(fullname, _FILE)


if _TARGET and _FILE:
    sys.meta_path.insert(0, _MutantFinder())
"""


@dataclass(frozen=True)
class Mutant:
    path: str
    lineno: int
    col: int
    operator: str
    original: str
    mutated: str
    source: str


@dataclass(frozen=True)
class MutantResult:
    mutant: Mutant
    outcome: Outcome
    duration_s: float
    detail: str


@dataclass(frozen=True)
class MutationReport:
    base: str
    files: tuple[str, ...]
    total: int
    killed: int
    survived: tuple[MutantResult, ...]
    timeouts: int
    errors: int

    def as_dict(self) -> dict[str, object]:
        return {
            "base": self.base,
            "files": list(self.files),
            "total": self.total,
            "killed": self.killed,
            "timeouts": self.timeouts,
            "errors": self.errors,
            "survived": [
                {
                    "path": item.mutant.path,
                    "lineno": item.mutant.lineno,
                    "col": item.mutant.col,
                    "operator": item.mutant.operator,
                    "original": item.mutant.original,
                    "mutated": item.mutant.mutated,
                }
                for item in self.survived
            ],
        }


def is_critical_path(rel: str) -> bool:
    """Whether `rel` is a security, approval, vault, money, or lifecycle Python module."""
    if not rel.endswith(".py") or rel.endswith("/__init__.py") or rel.startswith("tests/"):
        return False
    return rel.startswith(CRITICAL_PREFIXES)


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            ids.add(id(node.body[0].value))
    return ids


def _is_type_checking_if(node: ast.If) -> bool:
    test = node.test
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    return isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"


def _collect_sites(
    tree: ast.Module, lines: set[int] | None
) -> list[tuple[tuple[tuple[str, int | None], ...], str, int, int]]:
    """Return AST node paths to mutate: `(path_steps, operator_kind, lineno, col)`."""
    docs = _docstring_nodes(tree)
    sites: list[tuple[tuple[tuple[str, int | None], ...], str, int, int]] = []

    def walk(node: ast.AST, path: tuple[tuple[str, int | None], ...]) -> None:
        if id(node) in docs:
            return
        if isinstance(node, ast.If) and _is_type_checking_if(node):
            return
        lineno = getattr(node, "lineno", 0)
        col = getattr(node, "col_offset", 0)
        in_scope = lines is None or lineno in lines
        if in_scope:
            if (
                isinstance(node, ast.Compare)
                and len(node.ops) == 1
                and type(node.ops[0]) in _CMP_FLIPS
            ):
                sites.append((path, "cmp", lineno, col))
            elif isinstance(node, ast.BoolOp):
                sites.append((path, "boolop", lineno, col))
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                sites.append((path, "not", lineno, col))
            elif isinstance(node, ast.Constant) and type(node.value) is bool:
                sites.append((path, "bool", lineno, col))

        for field, value in ast.iter_fields(node):
            if field in ("annotation", "returns", "type_comment", "decorator_list"):
                continue
            if isinstance(value, ast.AST):
                walk(value, (*path, (field, None)))
            elif isinstance(value, list):
                for idx, item in enumerate(cast(list[object], value)):
                    if isinstance(item, ast.AST):
                        walk(item, (*path, (field, idx)))

    walk(tree, ())
    return sites


def _resolve(
    tree: ast.AST, path: tuple[tuple[str, int | None], ...]
) -> tuple[ast.AST, str, int | None, ast.AST]:
    parent = tree
    for field, idx in path[:-1]:
        attr = getattr(parent, field)
        parent = attr[idx] if idx is not None else attr
    last_field, last_idx = path[-1]
    attr = getattr(parent, last_field)
    target = attr[last_idx] if last_idx is not None else attr
    return parent, last_field, last_idx, target


def _apply_site(
    tree: ast.Module, path: tuple[tuple[str, int | None], ...], operator: str
) -> tuple[str, str, str] | None:
    mutated_tree = copy.deepcopy(tree)
    parent, field, idx, target = _resolve(mutated_tree, path)
    original_code = ast.unparse(target)

    if operator == "cmp" and isinstance(target, ast.Compare):
        replacement_op = _CMP_FLIPS.get(type(target.ops[0]))
        if replacement_op is None:
            return None
        target.ops[0] = replacement_op()
        mutated_code = ast.unparse(target)
    elif operator == "boolop" and isinstance(target, ast.BoolOp):
        target.op = ast.Or() if isinstance(target.op, ast.And) else ast.And()
        mutated_code = ast.unparse(target)
    elif operator == "not" and isinstance(target, ast.UnaryOp):
        new_node = target.operand
        if idx is not None:
            getattr(parent, field)[idx] = new_node
        else:
            setattr(parent, field, new_node)
        mutated_code = ast.unparse(new_node)
    elif operator == "bool" and isinstance(target, ast.Constant) and type(target.value) is bool:
        target.value = not target.value
        mutated_code = ast.unparse(target)
    else:
        return None

    ast.fix_missing_locations(mutated_tree)
    return original_code, mutated_code, ast.unparse(mutated_tree) + "\n"


def generate_mutants(rel: str, source: str, lines: set[int] | None = None) -> list[Mutant]:
    """Generate AST mutants for `rel`, restricted to `lines` when provided."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    mutants: list[Mutant] = []
    for path, operator, lineno, col in _collect_sites(tree, lines):
        applied = _apply_site(tree, path, operator)
        if applied is None:
            continue
        original, mutated, full_source = applied
        mutants.append(
            Mutant(
                path=rel,
                lineno=lineno,
                col=col,
                operator=operator,
                original=original,
                mutated=mutated,
                source=full_source,
            )
        )
    return mutants


def _module_name(rel: str) -> str:
    return rel[:-3].replace("/", ".")


def tests_for_file(
    root: Path, rel: str, graph: selected_tests.Graph, durations: dict[str, float], max_tests: int
) -> list[str]:
    """Select the most direct and fastest pytest files covering `rel`."""
    selection = selected_tests.select([rel], root, graph)
    if not selection.tests:
        return []
    mod = _module_name(rel)
    stem = Path(rel).stem
    subsystem = rel.split("/")[1] if "/" in rel else ""
    tier0: list[str] = []
    tier1: list[str] = []
    tier2: list[str] = []
    for test_path in selection.tests:
        facts = graph.facts.get(test_path)
        same_area = bool(subsystem and f"/{subsystem}/" in test_path)
        direct_import = bool(facts and mod in facts.names)
        stem_match = stem in Path(test_path).stem
        if direct_import or (same_area and stem_match):
            tier0.append(test_path)
        elif same_area:
            tier1.append(test_path)
        else:
            tier2.append(test_path)
    for bucket in (tier0, tier1, tier2):
        bucket.sort(key=lambda item: (durations.get(item, 5.0), item))
    ranked = tier0 + tier1 + tier2
    fast = [path for path in ranked if durations.get(path, 5.0) <= 15.0]
    chosen = (fast or ranked)[:max_tests]
    return chosen


def run_mutant(
    root: Path, mutant: Mutant, test_files: list[str], *, timeout_s: float
) -> MutantResult:
    """Run pytest against `mutant` via an isolated `sitecustomize` import overlay."""
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="atlas-mutant-") as scratch:
        overlay = Path(scratch)
        override = overlay / "mutated_module.py"
        override.write_text(mutant.source, encoding="utf-8")
        (overlay / "sitecustomize.py").write_text(_SITECUSTOMIZE, encoding="utf-8")

        env = {**os.environ}
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{overlay}{os.pathsep}{root}" + (
            f"{os.pathsep}{existing}" if existing else ""
        )
        env["ATLAS_MUTANT_MODULE"] = _module_name(mutant.path)
        env["ATLAS_MUTANT_FILE"] = str(override)
        env["PYTHONHASHSEED"] = "0"
        env["TZ"] = "UTC"

        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-x", "--no-header", *test_files],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return MutantResult(mutant, "timeout", time.monotonic() - started, "pytest timed out")

    elapsed = time.monotonic() - started
    output = (proc.stdout + "\n" + proc.stderr).strip()
    if proc.returncode == 0:
        return MutantResult(mutant, "survived", elapsed, output[-400:])
    if proc.returncode in (1, 2, 4):
        return MutantResult(mutant, "killed", elapsed, output[-200:])
    return MutantResult(mutant, "error", elapsed, f"exit {proc.returncode}: {output[-300:]}")


def mutate_files(
    root: Path,
    *,
    base: str | None,
    files: list[str] | None,
    max_mutants: int,
    max_tests: int,
    timeout_s: float,
    workers: int,
) -> MutationReport:
    """Run diff-scoped (or explicit-file) mutation testing and return a structured report."""
    repo = check_changes.Repo(root)
    resolved_base = base or repo.base() or "HEAD"
    targets: dict[str, set[int] | None] = {}
    if files:
        for rel in files:
            if (root / rel).is_file() and rel.endswith(".py"):
                targets[rel] = None
    else:
        added = repo.added_lines(resolved_base)
        for rel, line_entries in sorted(added.items()):
            if is_critical_path(rel) and (root / rel).is_file():
                targets[rel] = {num for num, _ in line_entries}

    if not targets:
        return MutationReport(resolved_base, (), 0, 0, (), 0, 0)

    graph = selected_tests.Graph.build(root)
    durations = selected_tests.durations_at(root)
    work: list[tuple[Mutant, list[str]]] = []
    active_files: list[str] = []
    for rel, lines in sorted(targets.items()):
        test_files = tests_for_file(root, rel, graph, durations, max_tests)
        if not test_files:
            continue
        source = (root / rel).read_text(encoding="utf-8")
        mutants = generate_mutants(rel, source, lines)
        if not mutants:
            continue
        active_files.append(rel)
        for mutant in mutants:
            if len(work) >= max_mutants:
                break
            work.append((mutant, test_files))
        if len(work) >= max_mutants:
            break

    if not work:
        return MutationReport(resolved_base, tuple(active_files), 0, 0, (), 0, 0)

    def _run_item(item: tuple[Mutant, list[str]]) -> MutantResult:
        return run_mutant(root, item[0], item[1], timeout_s=timeout_s)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        results = list(pool.map(_run_item, work))

    killed = sum(1 for r in results if r.outcome == "killed")
    timeouts = sum(1 for r in results if r.outcome == "timeout")
    errors = sum(1 for r in results if r.outcome == "error")
    survived = tuple(r for r in results if r.outcome == "survived")
    return MutationReport(
        base=resolved_base,
        files=tuple(active_files),
        total=len(results),
        killed=killed,
        survived=survived,
        timeouts=timeouts,
        errors=errors,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diff-scoped AST mutation testing for Atlas.")
    parser.add_argument("--base", default=None, help="Git base ref for changed lines.")
    parser.add_argument("--files", nargs="*", default=None, help="Explicit Python files to mutate.")
    parser.add_argument("--max-mutants", type=int, default=40, help="Maximum mutants to execute.")
    parser.add_argument(
        "--max-tests", type=int, default=12, help="Fastest pytest files per target."
    )
    parser.add_argument("--timeout", type=float, default=60.0, help="Per-mutant pytest timeout.")
    parser.add_argument("--workers", type=int, default=4, help="Parallel mutant workers.")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON report.")
    parser.add_argument(
        "--fail-on-survivor", action="store_true", help="Exit 1 if any mutant survives."
    )
    args = parser.parse_args(argv)

    report = mutate_files(
        ROOT,
        base=args.base,
        files=args.files,
        max_mutants=args.max_mutants,
        max_tests=args.max_tests,
        timeout_s=args.timeout,
        workers=args.workers,
    )
    if args.as_json:
        print(json.dumps(report.as_dict(), indent=2))
    elif report.total == 0:
        print("mutate_diff: no critical changed lines with mutants to test")
    else:
        rate = 100.0 * report.killed / report.total
        print(
            f"mutate_diff: {report.killed}/{report.total} killed ({rate:.1f}%), "
            f"{len(report.survived)} survived, {report.timeouts} timeouts, {report.errors} errors"
        )
        for item in report.survived:
            m = item.mutant
            print(
                f"  SURVIVED {m.path}:{m.lineno}:{m.col} [{m.operator}] {m.original} -> {m.mutated}"
            )
    if args.fail_on_survivor and (report.survived or report.errors):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
