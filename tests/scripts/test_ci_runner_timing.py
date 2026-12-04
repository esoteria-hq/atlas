"""Runner timestamps can bound a successful static job when GitHub omits its steps."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from ci_budgets import main

SECOND = 10**9
SHA = "23cfb2344dd9c213e2e4da58df4d70a5dd7814bc"
SOURCE_SHA = "9e5043d180d99050859b4f2dc56d12892e8c0ce06"


@pytest.fixture
def report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    start = datetime(2026, 12, 4, tzinfo=UTC)
    at = int(start.timestamp()) * SECOND
    job: dict[str, Any] = {
        "name": "python-static",
        "id": 144735584026,
        "run_id": 47242092848,
        "run_attempt": 1,
        "head_sha": SOURCE_SHA,
        "status": "completed",
        "conclusion": "success",
        "labels": ["atlas-ci"],
        "started_at": start.isoformat(),
        "completed_at": start.replace(second=58).isoformat(),
        "steps": [],
    }
    response = tmp_path / "jobs.json"
    command = tmp_path / "gh"
    command.write_text('#!/bin/sh\ncat "$TIMING_TEST_RESPONSE"\n')
    command.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("GITHUB_REPOSITORY", "esoteria-hq/atlas")
    monkeypatch.setenv("GITHUB_RUN_ID", str(job["run_id"]))
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", str(job["run_attempt"]))
    monkeypatch.setenv("GITHUB_SHA", SHA)
    monkeypatch.setenv("CI_SOURCE_SHA", SOURCE_SHA)
    monkeypatch.setenv("TIMING_TEST_RESPONSE", str(response))
    proof = [str(job["id"]), "1", SHA, str(at + 8_800_000_000), str(SECOND)]
    proof += [str(at + 9_100_000_000), str(SECOND + 300_000_000)]
    proof += [str(at + 49_950_000_000), str(42_150_000_000)]
    return {"job": job, "response": response, "proof": proof}


def evaluate(report: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> int:
    report["response"].write_text(json.dumps({"total_count": 1, "jobs": [report["job"]]}))
    monkeypatch.setenv("CI_STATIC_TIMING", " ".join(report["proof"]))
    return main(["jobs"])


@pytest.mark.parametrize("merge_candidate", [False, True])
def test_a_valid_record_supplies_conservative_phase_times(
    report: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    merge_candidate: bool,
) -> None:
    if merge_candidate:
        report["job"]["head_sha"] = SHA
        monkeypatch.setenv("CI_SOURCE_SHA", SHA)

    assert evaluate(report, monkeypatch) == 0

    assert (
        "python-static: setup 10/25 s, running 42/80 s, total 58/100 s" in capsys.readouterr().out
    )


@pytest.mark.parametrize("field", [0, 1, 2, 3, 5, 7, 8])
def test_a_mismatched_or_unordered_report_cannot_verify_timing(
    report: dict[str, Any], field: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    report["proof"][field] = "0"

    assert evaluate(report, monkeypatch) == 1


def test_a_runner_report_does_not_replace_complete_timing_data(
    report: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report["job"]["completed_at"] = "2026-12-04T00:01:46Z"
    report["job"]["steps"] = [
        {
            "name": "Run scripts/check python-static",
            "started_at": "2026-12-04T00:00:08Z",
            "completed_at": "2026-12-04T00:01:42Z",
        }
    ]
    assert evaluate(report, monkeypatch) == 1

    assert "running took 94 s, over its budget of 80 s" in capsys.readouterr().out


def test_a_timing_record_cannot_use_job_metadata_from_a_different_source_commit(
    report: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    report["job"]["head_sha"] = SHA

    assert evaluate(report, monkeypatch) == 1


def test_a_valid_report_keeps_the_existing_total_ceiling(
    report: dict[str, Any], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    report["job"]["completed_at"] = "2026-12-04T00:01:41Z"

    assert evaluate(report, monkeypatch) == 1
    assert "total took 101 s, over its budget of 100 s" in capsys.readouterr().out
