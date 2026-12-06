"""ci's final `check`: it passes only when every job passed, or was skipped because `changes`
said so; a merge candidate also needs each merge-only workflow its change reaches."""

import json
import subprocess
from typing import Any

import pytest
import yaml
from ci_changes import JOBS, SUITES
from release import ROOT

# The workflows only a merge candidate runs through ci.yml: each suite, and the native helpers.
MERGE_ONLY = (*SUITES, "native-helpers")


def ci_jobs() -> dict[str, dict[str, Any]]:
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())["jobs"]


def gate_passes(results: dict[str, Any], *, event: str = "pull_request") -> bool:
    """Whether ci's `check` step passes on these `needs` results."""
    steps = ci_jobs()["check"]["steps"]
    script = next(step["run"] for step in steps if step.get("name") == "every job passed")
    done = subprocess.run(
        ["bash", "-c", script],
        env={
            "RESULTS": json.dumps(results),
            "GITHUB_EVENT_NAME": event,
            "PATH": "/usr/bin:/bin",
        },
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


def needs(outcome: str, **others: str) -> dict[str, Any]:
    """`needs` with `changes` saying every test job runs, and each job `outcome` unless named."""
    results: dict[str, Any] = {
        "changes": {"result": "success", "outputs": dict.fromkeys((*JOBS, *SUITES), "true")},
        "python-static": {"result": "success", "outputs": {}},
        "cloud-computer": {"result": "skipped", "outputs": {}},
        "mac-commands": {"result": "skipped", "outputs": {}},
        "native-helpers": {"result": "skipped", "outputs": {}},
        "windows-desktop": {"result": "skipped", "outputs": {}},
        "mac-desktop": {"result": "skipped", "outputs": {}},
    }
    for job in JOBS:
        results[job] = {"result": others.get(job.replace("-", "_"), outcome), "outputs": {}}
    return results


def test_the_ci_gate_passes_when_every_job_passed() -> None:
    assert gate_passes(needs("success"))


@pytest.mark.parametrize("outcome", ["failure", "cancelled"])
def test_the_ci_gate_fails_on_a_job_that_did_not_pass(outcome: str) -> None:
    assert not gate_passes(needs("success", desktop=outcome))


def test_the_ci_gate_passes_a_job_changes_skipped() -> None:
    results = needs("success", desktop="skipped")
    results["changes"]["outputs"]["desktop"] = "false"

    assert gate_passes(results)


def test_the_ci_gate_fails_a_job_skipped_that_changes_said_should_run() -> None:
    assert not gate_passes(needs("success", desktop="skipped"))


def test_the_ci_gate_fails_when_changes_itself_failed() -> None:
    results = needs("skipped")
    results["changes"] = {"result": "failure", "outputs": {}}

    assert not gate_passes(results)


@pytest.mark.parametrize(
    ("result", "passes"),
    [("success", True), ("skipped", False), ("failure", False), ("cancelled", False)],
)
@pytest.mark.parametrize("workflow", MERGE_ONLY)
def test_the_merge_gate_requires_each_merge_only_workflow_to_pass(
    workflow: str, result: str, passes: bool
) -> None:
    results = needs("success")
    for name in MERGE_ONLY:
        results[name] = {"result": result if name == workflow else "success", "outputs": {}}

    assert gate_passes(results, event="merge_group") is passes


@pytest.mark.parametrize("suite", SUITES)
def test_the_merge_gate_passes_a_suite_the_candidates_change_doesnt_reach(suite: str) -> None:
    results = needs("success")
    for name in (*SUITES, "native-helpers"):
        results[name] = {"result": "success", "outputs": {}}
    results["changes"]["outputs"][suite] = "false"
    results[suite] = {"result": "skipped", "outputs": {}}

    assert gate_passes(results, event="merge_group")
