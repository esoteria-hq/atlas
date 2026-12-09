"""Tests for the autonomous outer-loop autofix helper."""

from __future__ import annotations

from pathlib import Path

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
