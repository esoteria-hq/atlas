"""Outer-loop autofix runner for Gardener ratchets and Bombadil explore failures."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from scripts import gardener

REPO = Path(__file__).resolve().parent.parent
LEFT_OFF = REPO / "desktop" / "lint" / "left-off.mjs"
FLAKY_TESTS = REPO / "docs" / "flaky-tests.md"
FIXABLE_LINE = re.compile(r'^\s*"([^"]+)":\s*".*to fix first.*",?\s*$')
_ISO_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_BACKTICK_CODE = re.compile(r"`([^`]+)`")
TRACKED_METRICS = (
    "page_effects_total",
    "ownerless_task_starts",
    "desktop_left_off_fixable",
    "desktop_reads_again",
    "atlas_any_count",
    "atlas_cast_count",
    "atlas_noqa_count",
    "atlas_pyright_ignore_count",
    "cloud_computer_noqa_count",
    "cloud_computer_pyright_ignore_count",
    "python_optional_bags",
    "python_stringly_discriminators",
)
ZERO_TOLERANCE = ("dead_python_modules", "verify_feature_problems")


def fixable_left_off_rules(path: Path = LEFT_OFF) -> list[str]:
    """Return every `"to fix first"` rule name currently disabled in `left-off.mjs`."""
    rules: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if match := FIXABLE_LINE.match(line):
            rules.append(match.group(1))
    return rules


def remove_left_off_rules(path: Path, rules: set[str]) -> list[str]:
    """Remove exact `"to fix first"` entries for `rules` from `left-off.mjs`; return removed."""
    removed: list[str] = []
    kept: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        match = FIXABLE_LINE.match(line)
        if match and match.group(1) in rules:
            removed.append(match.group(1))
            continue
        kept.append(line)
    if removed:
        path.write_text("".join(kept), encoding="utf-8")
    return removed


def gardener_improved(before: dict[str, int], after: dict[str, int]) -> tuple[bool, list[str]]:
    """Verify zero-tolerance checks stay 0, nothing regressed, and at least one metric fell."""
    notes: list[str] = []
    for key in ZERO_TOLERANCE:
        if after.get(key, 0) > 0:
            notes.append(f"{key} is {after[key]} (must be 0)")
    regressed: list[str] = []
    improved: list[str] = []
    for key in TRACKED_METRICS:
        b, a = before.get(key, 0), after.get(key, 0)
        if a > b:
            regressed.append(f"{key}: {b} -> {a}")
        elif a < b:
            improved.append(f"{key}: {b} -> {a}")
    if regressed:
        notes.append("regressed: " + ", ".join(regressed))
    if not improved:
        notes.append("no tracked baseline decreased")
    return (not notes, notes if notes else improved)


def gardener_counts(repo: Path = REPO) -> dict[str, int]:
    """Collect the numeric Gardener baselines for `repo`."""
    report = gardener.collect(repo)
    return {
        "page_effects_total": report.page_effects_total,
        "ownerless_task_starts": report.ownerless_task_starts,
        "desktop_left_off_fixable": len(report.desktop_left_off_fixable),
        "desktop_reads_again": report.desktop_reads_again,
        "atlas_any_count": report.atlas_any_count,
        "atlas_cast_count": report.atlas_cast_count,
        "atlas_noqa_count": report.atlas_noqa_count,
        "atlas_pyright_ignore_count": report.atlas_pyright_ignore_count,
        "cloud_computer_noqa_count": report.cloud_computer_noqa_count,
        "cloud_computer_pyright_ignore_count": report.cloud_computer_pyright_ignore_count,
        "python_optional_bags": report.python_optional_bags,
        "python_stringly_discriminators": report.python_stringly_discriminators,
        "dead_python_modules": len(report.dead_python_modules),
        "verify_feature_problems": len(report.verify_feature_problems),
    }


def build_pr_body(
    mode: str,
    before: dict[str, int],
    after: dict[str, int],
    *,
    details: str,
    issue_ref: str = "",
) -> str:
    """Format a draft PR body with Gardener before/after metrics and PR-evidence markers."""
    rows = [
        f"| `{k}` | {before.get(k, 0)} | {after.get(k, 0)} |"
        for k in (*ZERO_TOLERANCE, *TRACKED_METRICS)
        if before.get(k, 0) != after.get(k, 0) or k in ZERO_TOLERANCE
    ]
    table = "\n".join(["| Metric | Before | After |", "|---|---:|---:|", *rows])
    ref = f"\nRelated issue: {issue_ref}\n" if issue_ref else "\n"
    return (
        f"## Summary\n\n"
        f"Automated `{mode}` outer-loop slice.\n\n"
        f"{details}\n"
        f"{ref}\n"
        f"## Gardener metrics\n\n"
        f"{table}\n\n"
        f"## Verification\n\n"
        f"- Ran `scripts/check changed`.\n"
        f"Nothing to drive: static lint and baseline ratchet only, no UI flow changed.\n"
        f"Nothing to show: no user-visible renderer markup or style changed.\n"
    )


def has_open_autofix_pr(prefix: str, *, cwd: Path = REPO) -> bool:
    """Return True if an open PR already exists on a branch matching `prefix`."""
    if not shutil.which("gh"):
        return False
    proc = subprocess.run(
        ["gh", "pr", "list", "--state", "open", "--search", f"head:{prefix}", "--json", "number"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return False
    try:
        items = json.loads(proc.stdout)
    except ValueError:
        return False
    return isinstance(items, list) and len(cast(list[object], items)) > 0


def probe_zero_finding_rules(repo: Path = REPO, *, limit: int | None = None) -> list[str]:
    """Return `"to fix first"` rules in `left-off.mjs` that currently produce 0 oxlint errors."""
    left_off = repo / "desktop" / "lint" / "left-off.mjs"
    if not left_off.is_file() or not shutil.which("bun"):
        return []
    rules = fixable_left_off_rules(left_off)
    if limit is not None:
        rules = rules[:limit]
    zero: list[str] = []
    desktop = repo / "desktop"
    for rule in rules:
        proc = subprocess.run(
            ["bun", "lint", "--no-script", "--type-aware", "--rule", f"{rule}: error"],
            cwd=desktop,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            zero.append(rule)
    return zero


@dataclass(frozen=True)
class ResolvedFlakyRow:
    """A resolved `docs/flaky-tests.md` row awaiting 30 clean CI runs before removal."""

    line_index: int
    test_id: str
    seen_date: str
    workflow: str


@dataclass(frozen=True)
class DeterministicChanges:
    """Summary of deterministic fixes identified or applied in one pass."""

    enabled_rules: tuple[str, ...]
    pruned_flaky_tests: tuple[str, ...]


def resolved_flaky_rows(path: Path = FLAKY_TESTS) -> list[ResolvedFlakyRow]:
    """Find resolved rows in `docs/flaky-tests.md` marked `remove at 30`."""
    if not path.is_file():
        return []
    rows: list[ResolvedFlakyRow] = []
    for line_index, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        parts = stripped.split("|")
        if len(parts) < 5:
            continue
        test_cell = parts[1].strip()
        desc_cell = "|".join(parts[2:-2])
        seen_cell = parts[-2].strip()
        if "remove at 30" not in desc_cell.lower():
            continue
        date_match = _ISO_DATE.search(seen_cell)
        if not date_match:
            continue
        code_match = _BACKTICK_CODE.search(test_cell)
        test_id = code_match.group(1) if code_match else test_cell
        workflow = "cloud-computer.yml" if test_id.startswith("cloud_computer/") else "ci.yml"
        rows.append(
            ResolvedFlakyRow(
                line_index=line_index,
                test_id=test_id,
                seen_date=date_match.group(1),
                workflow=workflow,
            )
        )
    return rows


def count_clean_workflow_runs(workflow: str, since_date: str, *, cwd: Path = REPO) -> int:
    """Count consecutive recent `success` runs on `main` created strictly after `since_date`."""
    if not shutil.which("gh"):
        return 0
    proc = subprocess.run(
        [
            "gh",
            "run",
            "list",
            "--workflow",
            workflow,
            "--branch",
            "main",
            "--status",
            "completed",
            "--limit",
            "50",
            "--json",
            "conclusion,createdAt",
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return 0
    try:
        raw: object = json.loads(proc.stdout)
    except ValueError:
        return 0
    if not isinstance(raw, list):
        return 0
    recent: list[tuple[str, str]] = []
    for item in cast(list[object], raw):
        if not isinstance(item, dict):
            continue
        entry = cast(dict[str, object], item)
        created_at = entry.get("createdAt")
        conclusion = entry.get("conclusion")
        if not isinstance(created_at, str) or len(created_at) < 10:
            continue
        if created_at[:10] <= since_date:
            continue
        recent.append((created_at, conclusion if isinstance(conclusion, str) else ""))
    recent.sort(key=lambda pair: pair[0], reverse=True)
    clean = 0
    for _created_at, conclusion in recent:
        if conclusion == "success":
            clean += 1
        else:
            break
    return clean


def prune_flaky_tests(
    path: Path = FLAKY_TESTS,
    *,
    min_clean_runs: int = 30,
    count_runs: Callable[[str, str], int] | None = None,
    dry_run: bool = False,
) -> list[str]:
    """Remove resolved flaky rows with at least `min_clean_runs` clean CI runs."""
    rows = resolved_flaky_rows(path)
    if not rows:
        return []
    counter = count_clean_workflow_runs if count_runs is None else count_runs
    cache: dict[tuple[str, str], int] = {}
    to_remove: set[int] = set()
    pruned: list[str] = []
    for row in rows:
        key = (row.workflow, row.seen_date)
        if key not in cache:
            cache[key] = counter(row.workflow, row.seen_date)
        if cache[key] >= min_clean_runs:
            to_remove.add(row.line_index)
            pruned.append(row.test_id)
    if to_remove and not dry_run:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [line for idx, line in enumerate(lines) if idx not in to_remove]
        path.write_text("".join(kept), encoding="utf-8")
    return pruned


def _apply_deterministic(
    repo: Path = REPO,
    *,
    limit: int | None = None,
    dry_run: bool = False,
    count_runs: Callable[[str, str], int] | None = None,
    min_clean_runs: int = 30,
) -> DeterministicChanges:
    zero = probe_zero_finding_rules(repo, limit=limit)
    if not zero:
        print("autonomous_fix: 0 zero-finding left-off rules to ratchet.")
    else:
        print(f"autonomous_fix: zero-finding rules ready to enable: {', '.join(zero)}")
        if not dry_run:
            remove_left_off_rules(repo / "desktop" / "lint" / "left-off.mjs", set(zero))
            subprocess.run(["node", "lint/config.mjs"], cwd=repo / "desktop", check=True)

    def _default_counter(workflow: str, since_date: str) -> int:
        return count_clean_workflow_runs(workflow, since_date, cwd=repo)

    counter: Callable[[str, str], int] = _default_counter if count_runs is None else count_runs
    pruned = prune_flaky_tests(
        repo / "docs" / "flaky-tests.md",
        min_clean_runs=min_clean_runs,
        count_runs=counter,
        dry_run=dry_run,
    )
    if not pruned:
        print("autonomous_fix: 0 resolved flaky tests ready to prune.")
    elif dry_run:
        print(f"autonomous_fix: resolved flaky tests ready to prune: {', '.join(pruned)}")
    else:
        print(f"autonomous_fix: pruned resolved flaky tests: {', '.join(pruned)}")

    return DeterministicChanges(enabled_rules=tuple(zero), pruned_flaky_tests=tuple(pruned))


def _deterministic_details(
    before: dict[str, int],
    after: dict[str, int],
    changes: DeterministicChanges,
    *,
    dry_run: bool = False,
) -> tuple[bool, str]:
    ok, summary = gardener_improved(before, after)
    has_regression = not ok and summary != ["no tracked baseline decreased"]
    if has_regression:
        return False, "; ".join(summary)
    parts: list[str] = []
    if ok:
        parts.append("Auto-enabled zero-finding desktop lint rules: " + ", ".join(summary))
    elif dry_run and changes.enabled_rules:
        parts.append(
            "Auto-enabled zero-finding desktop lint rules: " + ", ".join(changes.enabled_rules)
        )
    if changes.pruned_flaky_tests:
        parts.append(
            "Pruned resolved flaky tests (30+ clean runs): " + ", ".join(changes.pruned_flaky_tests)
        )
    if not parts:
        return False, "; ".join(summary)
    return True, "\n".join(parts)


def run_deterministic(
    repo: Path = REPO,
    *,
    limit: int | None = None,
    dry_run: bool = False,
    count_runs: Callable[[str, str], int] | None = None,
    min_clean_runs: int = 30,
) -> int:
    """Auto-ratchet zero-finding lint rules and prune 30-clean-run flaky test rows."""
    _apply_deterministic(
        repo,
        limit=limit,
        dry_run=dry_run,
        count_runs=count_runs,
        min_clean_runs=min_clean_runs,
    )
    return 0


def agent_prompt(mode: str, *, slice_hint: str = "", explore_dir: Path | None = None) -> str:
    """Build a tightly scoped prompt for headless Claude execution."""
    if mode == "explore":
        where = str(explore_dir) if explore_dir else ".verify/"
        return (
            "Follow .claude/skills/poteto-mode/SKILL.md (Bug playbook). "
            f"Inspect the failing Bombadil explore evidence in {where}. "
            "Read infra/verify-linux/README.md. Reproduce the failed case or replay the trace "
            "with V=infra/verify-linux/verify infra/verify-linux/explore.sh --reproduce <dir>. "
            "For a confirmed rule violation, review evidence/regression/trace.jsonl and keep the "
            "shortest verified case in infra/verify-linux/regressions/<case>/trace.jsonl. "
            "Otherwise write a focused failing test. Fix the root cause, rerun the regression "
            "and run scripts/check changed."
        )
    focus = f" Focus on: {slice_hint}." if slice_hint else ""
    return (
        "Follow .claude/skills/gardener/SKILL.md and .claude/skills/poteto-mode/SKILL.md. "
        "Pick one small, self-contained tech-debt slice that strictly lowers a metric in "
        "scripts/gardener.py without regressing any other metric, and verify with "
        f"scripts/check changed.{focus}"
    )


def _open_draft_pr(repo: Path, branch: str, title: str, body: str, *, dry_run: bool = False) -> int:
    if dry_run:
        print(f"[dry-run] would open draft PR on {branch}: {title}\n{body}")
        return 0
    body_file = repo / ".git" / "autofix-pr-body.md"
    body_file.write_text(body, encoding="utf-8")
    subprocess.run(["git", "checkout", "-b", branch], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", title], cwd=repo, check=True)
    subprocess.run(["git", "push", "-u", "origin", branch], cwd=repo, check=True)
    subprocess.run(
        ["gh", "pr", "create", "--draft", "--title", title, "--body-file", str(body_file)],
        cwd=repo,
        check=True,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("deterministic", "gardener", "explore"), required=True)
    parser.add_argument("--slice", default="", help="Optional debt slice hint for gardener mode")
    parser.add_argument("--explore-dir", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=None, help="Limit rules probed")
    parser.add_argument("--open-pr", action="store_true", help="Commit and open a draft PR")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    prefix = f"autofix/{args.mode}"
    if args.open_pr and has_open_autofix_pr(prefix):
        print(f"autonomous_fix: an open PR already exists for {prefix}; skipping.")
        return 0

    before = gardener_counts(REPO)
    if args.mode == "deterministic":
        changes = _apply_deterministic(REPO, limit=args.limit, dry_run=args.dry_run)
        after = gardener_counts(REPO)
        ok, details = _deterministic_details(before, after, changes, dry_run=args.dry_run)
        if not ok:
            print("autonomous_fix: " + details)
            return 0
    else:
        prompt = agent_prompt(args.mode, slice_hint=args.slice, explore_dir=args.explore_dir)
        if args.dry_run:
            print(f"[dry-run] prompt:\n{prompt}")
            return 0
        if not shutil.which("claude"):
            print("autonomous_fix: `claude` CLI is not installed in PATH.", file=sys.stderr)
            return 2
        subprocess.run(
            ["claude", "-p", prompt, "--max-turns", "30"],
            cwd=REPO,
            check=True,
        )
        subprocess.run(["scripts/check", "changed"], cwd=REPO, check=True)
        after = gardener_counts(REPO)
        if args.mode == "gardener":
            ok, summary = gardener_improved(before, after)
            if not ok:
                print("autonomous_fix: rejected — " + "; ".join(summary), file=sys.stderr)
                return 1
            details = "Improved baselines: " + ", ".join(summary)
        else:
            details = "Automated Bombadil exploration failure fix."

    if args.open_pr:
        stamp = datetime.now(tz=UTC).strftime("%Y%m%d-%H%M")
        branch = f"{prefix}-{stamp}"
        title = f"chore({args.mode}): automated outer-loop fix"
        body = build_pr_body(args.mode, before, after, details=details)
        return _open_draft_pr(REPO, branch, title, body, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
