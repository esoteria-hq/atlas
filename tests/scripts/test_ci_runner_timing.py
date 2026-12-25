"""Runner timestamps can bound a successful static job when GitHub omits its steps."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from ci_budgets import main
from selected_tests import SHARDS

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
    monkeypatch.setenv(
        "CI_TIMINGS_PYTHON_STATIC", json.dumps({"timing": " ".join(report["proof"])})
    )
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


@pytest.mark.parametrize("missing", [None, "metadata", "record"])
def test_all_owned_merge_jobs_need_independent_records_when_steps_are_empty(
    report: dict[str, Any],
    missing: str | None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    groups = {
        "PYTHON_STATIC": ["python-static"],
        "PYTHON_TESTS": [f"python-tests ({i}/8 own)" for i in range(1, 9)],
        "DESKTOP": [
            "desktop (static)",
            "desktop (builds)",
            *[f"desktop ({i}/4)" for i in range(1, 5)],
        ],
        "CLOUD_COMPUTER": [f"cloud-computer / service ({i}/6)" for i in range(1, 7)],
        "REAL_APP": ["real-app"],
        "FORMAL": ["formal"],
    }
    jobs: list[dict[str, Any]] = []
    for group, names in groups.items():
        outputs: dict[str, str] = {}
        for i, name in enumerate(names, 1):
            check = str(report["job"]["id"] + len(jobs))
            jobs.append(
                report["job"]
                | {"name": name, "id": int(check), "completed_at": "2026-12-04T00:00:20Z"}
            )
            before, before_tick, entered, entered_tick, _, _ = map(int, report["proof"][3:])
            record = [
                check,
                "1",
                SHA,
                before,
                before_tick,
                entered,
                entered_tick,
                before + 3 * SECOND,
                before_tick + 3 * SECOND,
            ]
            outputs[f"timing-{i}"] = " ".join(map(str, record))
        if missing == "record" and group == "FORMAL":
            outputs.clear()
        monkeypatch.setenv(f"CI_TIMINGS_{group}", json.dumps(outputs))

    if missing == "metadata":
        jobs.pop()
    report["response"].write_text(json.dumps({"total_count": len(jobs), "jobs": jobs}))

    expected: dict[str, str] = {
        "metadata": "runner timing has no successful owned job in this attempt",
        "record": "formal: no completed timing data for its checking steps",
    }
    assert main(["jobs"]) == (0 if missing is None else 1)
    printed = capsys.readouterr().out
    if missing is None:
        assert printed.count("runner measured") == 23
    else:
        assert expected[missing] in printed


def test_a_check_run_cannot_supply_two_runner_records(
    report: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI_TIMINGS_DESKTOP", json.dumps({"timing-1": " ".join(report["proof"])}))

    with pytest.raises(SystemExit, match="repeated job ID"):
        evaluate(report, monkeypatch)


@pytest.mark.parametrize(
    ("checked_until", "expected"),
    [
        ("2026-12-04T00:01:00", []),
        (
            "2026-12-04T00:04:00",
            [
                "ci budgets: formal: running took 232 s, over its budget of 210 s",
                "ci budgets: formal: total took 241 s, over its budget of 240 s",
            ],
        ),
    ],
)
def test_a_rerun_holds_carried_over_jobs_to_their_budget_by_githubs_step_times(
    report: dict[str, Any],
    checked_until: str,
    expected: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    report["job"]["run_attempt"] = 2
    report["proof"][1] = "2"
    carried_over = report["job"] | {
        "name": "formal",
        "id": report["job"]["id"] + 100,
        "completed_at": f"{checked_until[:-1]}1Z",
        "steps": [
            {
                "name": "Run scripts/check formal",
                "started_at": "2026-12-04T00:00:08Z",
                "completed_at": f"{checked_until}Z",
            }
        ],
    }
    its_first_attempt = [str(report["job"]["id"] + 50), "1", *report["proof"][2:]]
    report["response"].write_text(
        json.dumps({"total_count": 2, "jobs": [report["job"], carried_over]})
    )
    monkeypatch.setenv("CI_TIMINGS_FORMAL", json.dumps({"timing": " ".join(its_first_attempt)}))
    monkeypatch.setenv(
        "CI_TIMINGS_PYTHON_STATIC", json.dumps({"timing": " ".join(report["proof"])})
    )

    assert main(["jobs"]) == int(bool(expected))

    printed = capsys.readouterr().out.splitlines()
    assert [line for line in printed if line.startswith("ci budgets:")] == expected


def test_a_record_from_a_later_attempt_fails(
    report: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    report["proof"][1] = "2"
    report["job"]["steps"] = [
        {
            "name": "Run scripts/check python-static",
            "started_at": "2026-12-04T00:00:08Z",
            "completed_at": "2026-12-04T00:00:50Z",
        }
    ]

    with pytest.raises(SystemExit, match="later attempt"):
        evaluate(report, monkeypatch)


def test_the_workflows_record_each_owned_check_before_and_after_the_test_step() -> None:
    workflows = Path(__file__).resolve().parents[2] / ".github" / "workflows"
    ci = yaml.load((workflows / "ci.yml").read_text(), Loader=yaml.BaseLoader)["jobs"]
    cloud = yaml.load((workflows / "cloud-computer.yml").read_text(), Loader=yaml.BaseLoader)
    expected = {
        "python-static": "scripts/check python-static",
        "python-tests": "scripts/check python-tests --record-durations $TESTS",
        "desktop": "scripts/check ${{ matrix.check }}",
        "real-app": "infra/verify-linux/smoke.sh",
        "formal": "scripts/check formal",
    }
    for owner, command in [(ci[name], command) for name, command in expected.items()] + [
        (cloud["jobs"]["service"], "scripts/check cloud-computer --shard=${{ matrix.shard }}/6")
    ]:
        steps = owner["steps"]
        index = next(i for i, step in enumerate(steps) if command in step.get("run", ""))
        before, tested, after = steps[index - 1 : index + 2]
        assert before["id"] == "timing_before"
        assert tested["env"]["CI_JOB_TIMING"] == "${{ runner.environment == 'self-hosted' }}"
        assert after["id"] == "timing_after"
        assert f"steps.{tested['id']}.outputs.stamp" in after["env"]["TIMING_ENTERED"]
        assert all(
            "steps.timing_after.outputs.record" in value
            for name, value in owner["outputs"].items()
            if name.startswith("timing")
        )
    assert len(ci["python-tests"]["outputs"]) == SHARDS
    assert len(ci["desktop"]["outputs"]) == len(ci["desktop"]["strategy"]["matrix"]["include"]) == 6
    for index in range(1, 7):
        assert (
            cloud["on"]["workflow_call"]["outputs"][f"timing-{index}"]["value"]
            == "${{ jobs.service.outputs.timing-" + str(index) + " }}"
        )
