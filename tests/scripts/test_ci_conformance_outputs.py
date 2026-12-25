"""The merge queue takes the exact checkout tested by each required conformance step."""

import json
import os
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
SHA = "23cfb2344dd9c213e2e4da58df4d70a5dd7814bc"
PROOFS = {
    "cloud-computer": {
        "service-1": "cloud-computer / service (1/6)",
        "service-2": "cloud-computer / service (2/6)",
        "service-3": "cloud-computer / service (3/6)",
        "service-4": "cloud-computer / service (4/6)",
        "service-5": "cloud-computer / service (5/6)",
        "service-6": "cloud-computer / service (6/6)",
        "conformance-core": "cloud-computer / conformance-core",
        "conformance-lifecycle": "cloud-computer / conformance-lifecycle",
        "coding-conformance": "cloud-computer / coding-conformance",
    },
    "mac-commands": {"box": "mac-commands / box"},
    "native-helpers": {
        "mac": "native-helpers / mac",
        "windows": "native-helpers / windows",
        "linux-x64": "native-helpers / linux-x64",
    },
    "windows-desktop": {
        "tests-1": "windows-desktop / tests (1/4)",
        "tests-2": "windows-desktop / tests (2/4)",
        "tests-3": "windows-desktop / tests (3/4)",
        "tests-4": "windows-desktop / tests (4/4)",
    },
    "mac-desktop": {
        "tests-1": "mac-desktop / tests (1/4)",
        "tests-2": "mac-desktop / tests (2/4)",
        "tests-3": "mac-desktop / tests (3/4)",
        "tests-4": "mac-desktop / tests (4/4)",
    },
}


def workflow(name: str) -> dict[str, Any]:
    return cast(
        dict[str, Any], yaml.load((WORKFLOWS / f"{name}.yml").read_text(), Loader=yaml.BaseLoader)
    )


def gate(results: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    steps = cast(list[dict[str, Any]], workflow("ci")["jobs"]["check"]["steps"])
    [step] = [step for step in steps if step.get("name") == "every conformance test passed"]
    return subprocess.run(
        ["bash", "-e", "-o", "pipefail", "-c", step["run"]],
        env=os.environ | {"RESULTS": json.dumps(results), "GITHUB_SHA": SHA},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def successful() -> dict[str, Any]:
    return {
        name: {"result": "success", "outputs": dict.fromkeys(proofs, SHA)}
        for name, proofs in PROOFS.items()
    }


def test_exact_merge_candidate_conformance_passes_without_a_jobs_api_read(
    successful: dict[str, Any],
) -> None:
    checked = gate(successful)

    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert SHA in checked.stdout


@pytest.mark.parametrize("value", [None, "other-commit"])
@pytest.mark.parametrize(
    ("name", "output", "job"),
    [(name, output, job) for name, outputs in PROOFS.items() for output, job in outputs.items()],
)
def test_missing_or_stale_proof_rejects_each_conformance_job(
    successful: dict[str, Any], name: str, output: str, job: str, value: str | None
) -> None:
    if value is None:
        del successful[name]["outputs"][output]
    else:
        successful[name]["outputs"][output] = value

    checked = gate(successful)

    assert checked.returncode == 1
    assert f"{job} has no passing test result for {SHA}" in checked.stdout


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_a_workflow_that_did_not_pass_cannot_prove_conformance(
    successful: dict[str, Any], result: str
) -> None:
    successful["cloud-computer"]["result"] = result

    checked = gate(successful)

    assert checked.returncode == 1
    assert all(job in checked.stdout for job in PROOFS["cloud-computer"].values())


def test_conformance_exports_the_test_outcome_and_checked_out_commit() -> None:
    cloud = workflow("cloud-computer")
    mac = workflow("mac-commands")
    helpers = workflow("helpers")
    windows_desktop = workflow("windows-desktop")
    mac_desktop = workflow("mac-desktop")
    cases = (
        (cloud, "service", "scripts/check cloud-computer --shard=${{ matrix.shard }}/6"),
        (cloud, "conformance-core", "infra/cloud-computer/conformance/in-docker.sh --system-core"),
        (
            cloud,
            "conformance-lifecycle",
            "infra/cloud-computer/conformance/in-docker.sh --system-lifecycle",
        ),
        (
            cloud,
            "coding-conformance",
            "infra/cloud-computer/conformance/in-docker.sh --only coding_job.py --agent all",
        ),
        (
            mac,
            "box",
            "bun run test tests/main/mac-commands-box.test.ts tests/main/coding-jobs-box.test.ts"
            " tests/main/coding-jobs-box-project.test.ts",
        ),
        (helpers, "mac", "python3 desktop/native/conformance/mac_selection_copy.py"),
        (
            helpers,
            "windows",
            "dotnet run --project "
            "desktop/native/conformance/windows-shortcuts/AtlasShortcutChecks.csproj",
        ),
        (
            helpers,
            "linux-x64",
            "xvfb-run -a python3 desktop/native/conformance/run.py "
            "desktop/native/linux/atlas-helper",
        ),
        (windows_desktop, "tests", "bun run test --shard=${{ matrix.shard }}/4"),
        (mac_desktop, "tests", "bun run test --shard=${{ matrix.shard }}/4"),
    )
    for spec, job, command in cases:
        steps = cast(list[dict[str, Any]], spec["jobs"][job]["steps"])
        [test] = [step for step in steps if step.get("id") == "tested"]
        [checkout] = [step for step in steps if step.get("id") == "source"]
        assert checkout["uses"].startswith("actions/checkout@")
        assert steps.index(checkout) < steps.index(test)
        assert test["run"] == command
        assert not test.get("continue-on-error")
        if spec is helpers:
            assert steps[-1] is test
            assert not any(step.get("continue-on-error") for step in steps)
        call = spec["on"]["workflow_call"]["outputs"]
        outputs = cast(dict[str, str], spec["jobs"][job]["outputs"])
        if job == "service":
            names = [f"service-{i}" for i in range(1, 7)]
        elif spec in (windows_desktop, mac_desktop):
            names = [f"tests-{i}" for i in range(1, 5)]
        else:
            names = [job]
        sharded = len(names) > 1
        for index, name in enumerate(names, 1):
            value = outputs[name]
            assert "steps.tested.outcome == 'success'" in value
            assert "steps.source.outputs.commit" in value
            if sharded:
                assert f"matrix.shard == {index} &&" in value
            assert call[name]["value"] == "${{ jobs." + job + ".outputs." + name + " }}"


@pytest.mark.parametrize(
    "unreached",
    ["cloud-computer", "mac-commands", "native-helpers", "windows-desktop", "mac-desktop"],
)
def test_a_suite_the_change_does_not_reach_needs_no_proof(
    successful: dict[str, Any], unreached: str
) -> None:
    successful[unreached] = {"result": "skipped", "outputs": {}}
    successful["changes"] = {
        "result": "success",
        "outputs": {suite: str(suite != unreached).lower() for suite in PROOFS},
    }

    checked = gate(successful)

    assert checked.returncode == 0, checked.stdout + checked.stderr
    reached = next(suite for suite in PROOFS if suite != unreached)
    del successful[reached]
    assert all(job in gate(successful).stdout for job in PROOFS[reached].values())
