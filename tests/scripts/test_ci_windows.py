"""CI's checks on a Windows PC: the desktop's tests run on one for a pull request that changes
the desktop or a file its tests read, and for a merge candidate whose change reaches them, in a
run group of the workflow's own; the Windows workflows read the repository and write nothing; the
engine's Windows job runs every Windows installer test file."""

import fnmatch
import re

import pytest
import yaml
from ci_changes import READ_BY_DESKTOP, is_engine_side
from release import ROOT

from tests.scripts.test_ci_workflows import WORKFLOWS, ci_jobs, jobs_of, triggers


def test_a_pr_runs_the_desktops_suite_on_windows_when_the_desktop_or_a_file_it_reads_changes() -> (
    None
):
    workflow = WORKFLOWS / "windows-desktop.yml"
    paths = {path.removesuffix("**") for path in triggers(workflow)["pull_request"]["paths"]}
    [job] = jobs_of(workflow).values()

    assert {"desktop/", *READ_BY_DESKTOP} <= paths
    assert job["runs-on"] == "windows-latest"
    assert job["strategy"]["matrix"]["shard"] == [1, 2, 3, 4]
    assert job["steps"][-1] == {
        "run": "bun run test --shard=${{ matrix.shard }}/4",
        "id": "tested",
        "working-directory": "desktop",
    }


def _read_by_desktop_tests() -> set[str]:
    """The repository's files outside desktop/ that a desktop test names by a path up and out of
    it (`../../../atlas/…`), from the repository's root."""
    found: set[str] = set()
    for test in (ROOT / "desktop" / "tests").rglob("*.ts*"):
        for up in re.findall(r"(?:\.\./)+[\w./-]+", test.read_text()):
            path = (test.parent / up).resolve()
            outside = path.is_relative_to(ROOT) and not path.is_relative_to(ROOT / "desktop")
            if outside and path.exists():
                found.add(path.relative_to(ROOT).as_posix())
    return found


def test_a_file_outside_the_desktop_that_its_tests_read_runs_them_on_each_computer() -> None:
    read = _read_by_desktop_tests()
    windows = triggers(WORKFLOWS / "windows-desktop.yml")["pull_request"]["paths"]

    assert "atlas/harness/codex_program.py" in read
    missing = [
        path
        for path in read
        if not any(fnmatch.fnmatch(path, pattern.replace("**", "*")) for pattern in windows)
    ]
    assert missing == []
    assert [path for path in read if is_engine_side(path)] == []


def test_the_queue_calls_the_windows_desktop_workflow() -> None:
    call = ci_jobs()["windows-desktop"]

    assert call["uses"] == "./.github/workflows/windows-desktop.yml"
    assert call["needs"] == "changes"
    assert set(triggers(WORKFLOWS / "windows-desktop.yml")) == {
        "pull_request",
        "workflow_call",
        "workflow_dispatch",
    }


def test_a_workflow_the_queue_calls_keeps_its_own_run_group() -> None:
    # A called workflow's `github.workflow` is its caller's, so `${{ github.workflow }}-…` would be
    # ci.yml's own group, and the call would wait on or cancel the run that made it.
    called = [ROOT / job["uses"].removeprefix("./") for job in ci_jobs().values() if "uses" in job]
    assert len(called) == 4
    for workflow in called:
        concurrency = yaml.safe_load(workflow.read_text())["concurrency"]
        assert "github.workflow" not in concurrency["group"], workflow.name
        assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}", (
            workflow.name
        )


@pytest.mark.parametrize("name", ["helpers.yml", "windows-desktop.yml", "windows-engine.yml"])
def test_the_windows_check_workflows_read_the_repository_and_write_nothing(name: str) -> None:
    workflow = yaml.safe_load((WORKFLOWS / name).read_text())

    assert workflow["permissions"] == {"contents": "read"}
    assert all("permissions" not in job for job in workflow["jobs"].values())


def test_the_windows_engine_job_runs_every_windows_installer_test_file() -> None:
    """They skip everywhere but Windows, so a file left off the job's list runs nowhere."""
    steps = jobs_of(WORKFLOWS / "windows-engine.yml")["engine"]["steps"]
    tests = next(step for step in steps if step.get("name") == "engine tests that hold on Windows")
    installer = (ROOT / "tests" / "scripts").glob("test_install_ps1*.py")

    unlisted = {f"tests/scripts/{test.name}" for test in installer} - set(tests["run"].split())

    assert unlisted == set()
