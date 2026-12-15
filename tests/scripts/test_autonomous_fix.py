"""Tests for the autonomous outer-loop autofix helper."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from scripts import autonomous_fix


def test_fixable_left_off_rules_and_removal(tmp_path: Path) -> None:
    sample = tmp_path / "left-off.mjs"
    sample.write_text(
        "export const LEFT_OFF = {\n"
        '  "eslint/no-new": "suspicious: 1 findings to fix first",\n'
        '  "eslint/no-eval": "pedantic: intentionally off",\n'
        '  "unicorn/no-new-array": "correctness: 2 findings to fix first",\n'
        "};\n",
        encoding="utf-8",
    )
    assert autonomous_fix.fixable_left_off_rules(sample) == [
        "eslint/no-new",
        "unicorn/no-new-array",
    ]
    removed = autonomous_fix.remove_left_off_rules(sample, {"eslint/no-new"})
    assert removed == ["eslint/no-new"]
    assert autonomous_fix.fixable_left_off_rules(sample) == ["unicorn/no-new-array"]
    assert '"eslint/no-eval"' in sample.read_text(encoding="utf-8")


def test_gardener_improved_enforces_strict_ratchet() -> None:
    base = {
        "page_effects_total": 226,
        "ownerless_task_starts": 45,
        "desktop_left_off_fixable": 64,
        "desktop_reads_again": 29,
        "atlas_any_count": 2781,
        "atlas_cast_count": 1858,
        "atlas_noqa_count": 102,
        "atlas_pyright_ignore_count": 39,
        "cloud_computer_noqa_count": 35,
        "cloud_computer_pyright_ignore_count": 54,
        "python_optional_bags": 61,
        "python_stringly_discriminators": 96,
        "dead_python_modules": 0,
        "verify_feature_problems": 0,
    }
    ok_same, notes_same = autonomous_fix.gardener_improved(base, dict(base))
    assert not ok_same
    assert "no tracked baseline decreased" in notes_same

    better = {**base, "desktop_left_off_fixable": 63}
    ok_better, improved = autonomous_fix.gardener_improved(base, better)
    assert ok_better
    assert improved == ["desktop_left_off_fixable: 64 -> 63"]

    regressed = {**better, "page_effects_total": 227}
    ok_reg, notes_reg = autonomous_fix.gardener_improved(base, regressed)
    assert not ok_reg
    assert any("regressed" in n for n in notes_reg)

    dead = {**better, "dead_python_modules": 1}
    ok_dead, notes_dead = autonomous_fix.gardener_improved(base, dead)
    assert not ok_dead
    assert any("dead_python_modules" in n for n in notes_dead)


def test_build_pr_body_includes_metrics_and_evidence_markers() -> None:
    before = {
        "desktop_left_off_fixable": 64,
        "dead_python_modules": 0,
        "verify_feature_problems": 0,
    }
    after = {"desktop_left_off_fixable": 63, "dead_python_modules": 0, "verify_feature_problems": 0}
    body = autonomous_fix.build_pr_body(
        "deterministic", before, after, details="Enabled 1 rule.", issue_ref="#123"
    )
    assert "| `desktop_left_off_fixable` | 64 | 63 |" in body
    assert "Nothing to drive:" in body
    assert "Nothing to show:" in body
    assert "#123" in body


_SAMPLE_FLAKY_MD = "\n".join(
    [
        "# Flaky tests",
        "",
        "| Test | What happens | Seen |",
        "|---|---|---|",
        (
            "| `cloud_computer/tests/test_chrome.py::test_popup` "
            "| Fixed; 0 of 30 clean runs; remove at 30. | 2026-12-01 |"
        ),
        (
            "| `tests/api/test_replies.py::test_lock` "
            "| Fixed; 0 of 30 clean runs; Remove at 30. | 2026-12-10 |"
        ),
        (
            '| `desktop/tests/main/obsidian.test.ts` ("reads notes") '
            "| Fixed; 0 of 30 clean runs; remove at 30. | 2026-12-07 <!-- allow-word: rep --> |"
        ),
        "| `tests/api/test_unfixed.py::test_flaky` | Timed out once in CI. | 2026-12-01 |",
        "",
    ]
)


def test_resolved_flaky_rows_parses_resolved_rows_and_workflows(tmp_path: Path) -> None:
    flaky = tmp_path / "flaky-tests.md"
    flaky.write_text(_SAMPLE_FLAKY_MD, encoding="utf-8")

    rows = autonomous_fix.resolved_flaky_rows(flaky)
    assert rows == [
        autonomous_fix.ResolvedFlakyRow(
            line_index=4,
            test_id="cloud_computer/tests/test_chrome.py::test_popup",
            seen_date="2026-12-01",
            workflow="cloud-computer.yml",
        ),
        autonomous_fix.ResolvedFlakyRow(
            line_index=5,
            test_id="tests/api/test_replies.py::test_lock",
            seen_date="2026-12-10",
            workflow="ci.yml",
        ),
        autonomous_fix.ResolvedFlakyRow(
            line_index=6,
            test_id="desktop/tests/main/obsidian.test.ts",
            seen_date="2026-12-07",
            workflow="ci.yml",
        ),
    ]


def test_count_clean_workflow_runs_counts_consecutive_successes_after_seen_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runs = [
        {"conclusion": "success", "createdAt": "2026-12-14T10:00:00Z"},
        {"conclusion": "success", "createdAt": "2026-12-13T10:00:00Z"},
        {"conclusion": "failure", "createdAt": "2026-12-12T10:00:00Z"},
        {"conclusion": "success", "createdAt": "2026-12-11T10:00:00Z"},
        {"conclusion": "success", "createdAt": "2026-12-10T23:59:59Z"},
    ]
    seen_cmds: list[list[str]] = []

    def fake_which(_name: str) -> str:
        return "/usr/bin/gh"

    def fake_missing(_name: str) -> None:
        return None

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen_cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(runs), stderr="")

    monkeypatch.setattr(autonomous_fix.shutil, "which", fake_which)
    monkeypatch.setattr(autonomous_fix.subprocess, "run", fake_run)

    assert autonomous_fix.count_clean_workflow_runs("ci.yml", "2026-12-10") == 2
    assert seen_cmds == [
        [
            "gh",
            "run",
            "list",
            "--workflow",
            "ci.yml",
            "--branch",
            "main",
            "--status",
            "completed",
            "--limit",
            "50",
            "--json",
            "conclusion,createdAt",
        ]
    ]

    same_day_only = [{"conclusion": "success", "createdAt": "2026-12-10T23:59:59Z"}]

    def fake_same_day(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(same_day_only), stderr="")

    monkeypatch.setattr(autonomous_fix.subprocess, "run", fake_same_day)
    assert autonomous_fix.count_clean_workflow_runs("ci.yml", "2026-12-10") == 0

    def fake_fail(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="err")

    monkeypatch.setattr(autonomous_fix.subprocess, "run", fake_fail)
    assert autonomous_fix.count_clean_workflow_runs("ci.yml", "2026-12-10") == 0

    monkeypatch.setattr(autonomous_fix.shutil, "which", fake_missing)
    assert autonomous_fix.count_clean_workflow_runs("ci.yml", "2026-12-10") == 0


def test_prune_flaky_tests_removes_only_rows_reaching_clean_run_threshold(tmp_path: Path) -> None:
    flaky = tmp_path / "flaky-tests.md"
    flaky.write_text(_SAMPLE_FLAKY_MD, encoding="utf-8")

    counts = {
        ("cloud-computer.yml", "2026-12-01"): 30,
        ("ci.yml", "2026-12-10"): 29,
        ("ci.yml", "2026-12-07"): 35,
    }
    pruned = autonomous_fix.prune_flaky_tests(
        flaky,
        min_clean_runs=30,
        count_runs=lambda wf, since: counts[(wf, since)],
    )
    assert pruned == [
        "cloud_computer/tests/test_chrome.py::test_popup",
        "desktop/tests/main/obsidian.test.ts",
    ]
    remaining = flaky.read_text(encoding="utf-8")
    assert "test_popup" not in remaining
    assert "obsidian.test.ts" not in remaining
    assert "tests/api/test_replies.py::test_lock" in remaining
    assert "tests/api/test_unfixed.py::test_flaky" in remaining

    before_noop = remaining
    pruned_again = autonomous_fix.prune_flaky_tests(
        flaky,
        min_clean_runs=30,
        count_runs=lambda _wf, _since: 12,
    )
    assert pruned_again == []
    assert flaky.read_text(encoding="utf-8") == before_noop


def test_run_deterministic_dry_run_vs_real_pruning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    flaky = docs / "flaky-tests.md"
    flaky.write_text(_SAMPLE_FLAKY_MD, encoding="utf-8")

    def no_rules(*_args: Any, **_kwargs: Any) -> list[str]:
        return []

    def fake_runs(workflow: str, since_date: str, **_kwargs: Any) -> int:
        return 31 if (workflow, since_date) == ("cloud-computer.yml", "2026-12-01") else 5

    monkeypatch.setattr(autonomous_fix, "probe_zero_finding_rules", no_rules)
    monkeypatch.setattr(autonomous_fix, "count_clean_workflow_runs", fake_runs)

    assert autonomous_fix.run_deterministic(tmp_path, dry_run=True) == 0
    assert flaky.read_text(encoding="utf-8") == _SAMPLE_FLAKY_MD

    assert autonomous_fix.run_deterministic(tmp_path, dry_run=False) == 0
    updated = flaky.read_text(encoding="utf-8")
    assert "test_popup" not in updated
    assert "tests/api/test_replies.py::test_lock" in updated
    assert "tests/api/test_unfixed.py::test_flaky" in updated


def test_main_deterministic_opens_pr_when_only_flaky_rows_pruned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    flaky = docs / "flaky-tests.md"
    flaky.write_text(_SAMPLE_FLAKY_MD, encoding="utf-8")

    base = {
        "page_effects_total": 10,
        "ownerless_task_starts": 2,
        "desktop_left_off_fixable": 5,
        "desktop_reads_again": 1,
        "atlas_any_count": 10,
        "atlas_cast_count": 5,
        "atlas_noqa_count": 1,
        "atlas_pyright_ignore_count": 1,
        "dead_python_modules": 0,
        "verify_feature_problems": 0,
    }
    opened: list[tuple[str, str, str]] = []

    def no_open_pr(*_args: Any, **_kwargs: Any) -> bool:
        return False

    def constant_counts(*_args: Any, **_kwargs: Any) -> dict[str, int]:
        return dict(base)

    def no_rules(*_args: Any, **_kwargs: Any) -> list[str]:
        return []

    def fake_runs(workflow: str, since_date: str, **_kwargs: Any) -> int:
        return 30 if (workflow, since_date) == ("cloud-computer.yml", "2026-12-01") else 0

    def fake_open_pr(
        _repo: Path, branch: str, title: str, body: str, *, dry_run: bool = False
    ) -> int:
        assert not dry_run
        opened.append((branch, title, body))
        return 0

    monkeypatch.setattr(autonomous_fix, "REPO", tmp_path)
    monkeypatch.setattr(autonomous_fix, "has_open_autofix_pr", no_open_pr)
    monkeypatch.setattr(autonomous_fix, "gardener_counts", constant_counts)
    monkeypatch.setattr(autonomous_fix, "probe_zero_finding_rules", no_rules)
    monkeypatch.setattr(autonomous_fix, "count_clean_workflow_runs", fake_runs)
    monkeypatch.setattr(autonomous_fix, "_open_draft_pr", fake_open_pr)

    rc = autonomous_fix.main(["--mode", "deterministic", "--open-pr"])
    assert rc == 0
    assert len(opened) == 1
    branch, _title, body = opened[0]
    assert branch.startswith("autofix/deterministic-")
    assert "cloud_computer/tests/test_chrome.py::test_popup" in body
    assert "test_popup" not in flaky.read_text(encoding="utf-8")


def test_main_deterministic_skips_pr_on_regression_even_when_flaky_rows_pruned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    flaky = docs / "flaky-tests.md"
    flaky.write_text(_SAMPLE_FLAKY_MD, encoding="utf-8")

    snapshots = iter(
        [
            {"page_effects_total": 10, "dead_python_modules": 0, "verify_feature_problems": 0},
            {"page_effects_total": 11, "dead_python_modules": 0, "verify_feature_problems": 0},
        ]
    )
    opened: list[str] = []

    def no_open_pr(*_args: Any, **_kwargs: Any) -> bool:
        return False

    def regressed_counts(*_args: Any, **_kwargs: Any) -> dict[str, int]:
        return next(snapshots)

    def no_rules(*_args: Any, **_kwargs: Any) -> list[str]:
        return []

    def fake_runs(workflow: str, since_date: str, **_kwargs: Any) -> int:
        return 30 if (workflow, since_date) == ("cloud-computer.yml", "2026-12-01") else 0

    def fake_open_pr(
        _repo: Path, branch: str, _title: str, _body: str, *, dry_run: bool = False
    ) -> int:
        assert not dry_run
        opened.append(branch)
        return 0

    monkeypatch.setattr(autonomous_fix, "REPO", tmp_path)
    monkeypatch.setattr(autonomous_fix, "has_open_autofix_pr", no_open_pr)
    monkeypatch.setattr(autonomous_fix, "gardener_counts", regressed_counts)
    monkeypatch.setattr(autonomous_fix, "probe_zero_finding_rules", no_rules)
    monkeypatch.setattr(autonomous_fix, "count_clean_workflow_runs", fake_runs)
    monkeypatch.setattr(autonomous_fix, "_open_draft_pr", fake_open_pr)

    rc = autonomous_fix.main(["--mode", "deterministic", "--open-pr"])
    assert rc == 0
    assert opened == []


def test_autonomous_fix_workflow_schedule_and_claude_cli_install() -> None:
    workflow_text = (
        autonomous_fix.REPO / ".github" / "workflows" / "autonomous-fix.yml"
    ).read_text(encoding="utf-8")
    assert 'cron: "23 7 * * 3"' in workflow_text
    assert "github.event_name == 'schedule'" in workflow_text
    assert "npm install -g @anthropic-ai/claude-code" in workflow_text
    assert (
        "steps.resolve.outputs.mode == 'gardener' || steps.resolve.outputs.mode == 'explore'"
        in workflow_text
    )
