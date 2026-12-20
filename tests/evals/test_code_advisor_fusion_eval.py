"""Tests for the `evals/code_advisor_fusion` coding benchmark fixtures, hidden verifiers, and
offline dry-run harness."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.code_advisor_fusion.run import (
    format_comparison_markdown,
    run_suite,
    summarize_mode,
)
from evals.code_advisor_fusion.tasks import TASKS, CodingTask, materialize_task, run_hidden_tests

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.task_id)
def test_every_coding_task_starts_failing_hidden_tests(task: CodingTask, tmp_path: Path) -> None:
    repo = materialize_task(task, tmp_path)
    passed, output = run_hidden_tests(task, repo)
    assert passed is False, f"Task {task.task_id} should fail before fixes, got:\n{output}"


async def test_code_advisor_fusion_eval_dry_run_compares_single_and_fusion() -> None:
    subset = TASKS[:2]
    single_out, fusion_out = await run_suite(
        subset,
        mode="compare",
        writer_model="gpt-6-luna",
        advisor_model="gpt-5.6-luna",
        advisor_effort="max",
        dry_run=True,
    )

    assert len(single_out) == 2
    assert len(fusion_out) == 2
    assert all(item.advisor_calls == 0 for item in single_out)
    assert all(item.advisor_calls == 2 for item in fusion_out)
    assert all(item.advisor_phases == {"plan": 1, "working": 0, "verify": 1} for item in fusion_out)

    single_summary = summarize_mode("single", single_out)
    fusion_summary = summarize_mode("fusion", fusion_out)
    assert single_summary.tasks == 2
    assert fusion_summary.advisor_calls == 4

    report = format_comparison_markdown(single_out, fusion_out)
    assert "Fusion delta:" in report
    assert subset[0].task_id in report
    assert subset[1].task_id in report
