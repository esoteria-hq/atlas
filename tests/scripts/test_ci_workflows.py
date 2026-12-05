"""CI's workflows: the mac-commands check runs whenever a file
its test runs does; no PR job checks a draft; a pull request's Linux checks run on GitHub's
machines, or on our own machine while it is up, and
the cloud computer's suite drives the stable Chrome a cloud computer installs; ci's test jobs run
when the change can affect them, and its `check` job waits on every other job (what it lets pass is
test_ci_gate.py); the desktop's static checks run beside its test shards, each
engine test shard keeps its times, and the desktop's packages come from bun.lock through one action
that keeps them between runs, at the one Bun the repo pins. The desktop release's own checks are
test_desktop_release_workflow.py."""

import ast
import fnmatch
import json
import re
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from ci_changes import JOBS, READ_BY_DESKTOP, SUITES, is_engine_side
from durations_from_ci import ARTIFACTS
from release import ROOT
from shard_times import ARTIFACT as SHARD_TIMES

from tests.waits import HANG_GUARD

WORKFLOWS = ROOT / ".github" / "workflows"
SKIPS_A_DRAFT = "${{ !github.event.pull_request.draft }}"
# ci's gate runs after a failed job too, so it can fail for it; a draft still skips it.
GATE_SKIPS_A_DRAFT = "${{ always() && !github.event.pull_request.draft }}"
# A job routed by its workflow's `where` runs even when `where` failed, on GitHub's machines.
AFTER_WHERE_SKIPS_A_DRAFT = "${{ !cancelled() && !github.event.pull_request.draft }}"
# The PR checks skip a draft and a merged or closed PR, whose edit checks out the base branch's tip;
# the mover has nothing to read in the queue, so it runs on an open, ready PR alone.
OPEN_PR = "!github.event.pull_request.draft && github.event.pull_request.state != 'closed'"
PR_CHECKS_RUN_WHEN = {
    ("ci.yml", "cloud-computer"): (
        "${{ github.event_name == 'merge_group' && "
        "needs.changes.outputs.cloud-computer == 'true' }}"
    ),
    ("ci.yml", "mac-commands"): (
        "${{ github.event_name == 'merge_group' && needs.changes.outputs.mac-commands == 'true' }}"
    ),
    ("ci.yml", "native-helpers"): "${{ github.event_name == 'merge_group' }}",
    ("ci.yml", "windows-desktop"): (
        "${{ github.event_name == 'merge_group' && "
        "needs.changes.outputs.windows-desktop == 'true' }}"
    ),
    ("helpers.yml", "windows-arm"): (
        "${{ !github.event.pull_request.draft && github.event_name != 'merge_group' }}"
    ),
    ("pr-evidence.yml", "evidence"): f"${{{{ {OPEN_PR} }}}}",
    ("pr-evidence.yml", "move-uploads"): (
        f"${{{{ !cancelled() && github.event_name == 'pull_request' && {OPEN_PR} }}}}"
    ),
}


def triggers(workflow: Path) -> dict[str, Any]:
    # YAML 1.1 reads the bare key `on` as true.
    return cast(dict[Any, Any], yaml.safe_load(workflow.read_text()))[True]


def jobs_of(workflow: Path) -> dict[str, dict[str, Any]]:
    return cast(dict[str, dict[str, Any]], yaml.safe_load(workflow.read_text())["jobs"])


def ci_jobs() -> dict[str, dict[str, Any]]:
    return jobs_of(WORKFLOWS / "ci.yml")


def runs_when_changed(job: str) -> str:
    return f"${{{{ !github.event.pull_request.draft && needs.changes.outputs.{job} == 'true' }}}}"


def test_every_pull_request_job_skips_a_draft_until_it_is_marked_ready() -> None:
    checked = [w for w in sorted(WORKFLOWS.glob("*.yml")) if "pull_request" in triggers(w)]
    assert checked

    for workflow in checked:
        types = triggers(workflow)["pull_request"]["types"]
        assert {"ready_for_review", "converted_to_draft"} <= set(types), workflow.name
        for name, job in jobs_of(workflow).items():
            if workflow.name == "ci.yml" and name in JOBS:
                expected = runs_when_changed(name)
            elif (workflow.name, name) == ("ci.yml", "check"):
                expected = GATE_SKIPS_A_DRAFT
            elif (workflow.name, name) in PR_CHECKS_RUN_WHEN:
                expected = PR_CHECKS_RUN_WHEN[workflow.name, name]
            elif (workflow.name, name) in ROUTED_BY_WHERE:
                expected = AFTER_WHERE_SKIPS_A_DRAFT
            else:
                expected = SKIPS_A_DRAFT
            assert job.get("if") == expected, (workflow.name, name)


def test_the_checks_mains_merge_queue_requires_run_for_a_queued_change() -> None:
    # A required check that never reports for the queue's change holds that PR in the queue
    # forever (docs/adr/2026-11-21-main-takes-changes-only-through-a-merge-queue.md).
    for name in ("ci.yml", "pr-evidence.yml"):
        assert "merge_group" in triggers(WORKFLOWS / name), name


def test_ci_runs_on_pull_requests_and_the_merge_queue_and_not_again_on_main() -> None:
    # Main takes the very commit the queue checked, so a run on main would only repeat it
    # (docs/adr/2026-11-22-main-takes-the-queues-commit-and-keeps-only-its-caches.md).
    assert set(triggers(WORKFLOWS / "ci.yml")) == {"pull_request", "merge_group"}


# Where a run's small jobs go (the first routing, the evidence check, the routing of other
# workflows, main's chores): our own machine while OWN_RUNNERS is on, never for a fork's pull
# request, else GitHub's. A private repository pays GitHub by the minute; its own machine doesn't.
SMALL_JOBS_RUN_ON = (
    "${{ vars.OWN_RUNNERS == 'on' && !github.event.pull_request.head.repo.fork && 'atlas-ci'"
    " || 'ubuntu-24.04' }}"
)
ON_OWN_FIRST = {
    ("ci.yml", "changes"),
    ("pr-evidence.yml", "evidence"),
    ("cloud-computer.yml", "where"),
    ("evidence-uploads.yml", "move"),
    ("test-times.yml", "times"),
}
CACHES = WORKFLOWS / "main-caches.yml"
# The file times the test shards are dealt by, kept on main after every merge.
TIMES = WORKFLOWS / "test-times.yml"


def cache_steps(steps: list[dict[str, Any]]) -> set[tuple[str, str]]:
    """The (path, key) of each step that restores or keeps a cache."""
    return {
        (str(step["with"]["path"]).strip(), str(step["with"]["key"]))
        for step in steps
        if str(step.get("uses", "")).startswith(
            ("actions/cache@", "actions/cache/restore@", "actions/cache/save@")
        )
    }


def test_every_cache_ci_reads_is_written_on_main_with_its_key_and_path() -> None:
    # A cache belongs to the branch that wrote it: PRs and the queue read main's, and a queue
    # run's own stays on its temporary branch, so main keeps them now that CI doesn't run there.
    read = {cache for job in ci_jobs().values() for cache in cache_steps(job.get("steps", []))}
    jobs = [*jobs_of(CACHES).values(), *jobs_of(TIMES).values()]
    written = {cache for job in jobs for cache in cache_steps(job["steps"])}

    assert read and read <= written
    assert any(step.get("uses") == DESKTOP_PACKAGES for job in jobs for step in job["steps"])
    for job in jobs_of(CACHES).values():
        # GitHub's machines read these caches; our own machine keeps its packages on its disk, so
        # while it takes the runs the caches aren't refreshed.
        assert job["runs-on"] == "ubuntu-24.04"
        assert job["if"] == "${{ vars.OWN_RUNNERS != 'on' }}"


def test_main_keeps_its_caches_whenever_what_a_key_hashes_changes_and_daily() -> None:
    action = (ROOT / ".github" / "actions" / "desktop-packages" / "action.yml").read_text()
    keys = (WORKFLOWS / "ci.yml").read_text() + action
    hashed = {
        name.strip().strip("'\"")
        for found in re.findall(r"hashFiles\(([^)]*)\)", keys)
        for name in found.split(",")
    }
    on = triggers(CACHES)
    paths = on["push"]["paths"]

    assert on["push"]["branches"] == ["main"]
    assert hashed
    for name in hashed:
        assert name in paths, name
    # The apt archives' keys are new each run, and an unused cache expires after a week.
    assert on["schedule"]
    assert "pull_request" not in on


DOCUMENT_TOOLS = ("libreoffice-writer", "poppler-utils", "ffmpeg")
APP_LIBRARIES = ("infra/verify-linux/apt-packages.txt",)
KEPT_LISTS = 'Dir::State::Lists="$HOME/apt-archives/lists"'


def kept(script: str) -> str:
    (line,) = (line.strip() for line in script.splitlines() if line.strip().startswith("kept="))
    return line


def apt_install(job: dict[str, Any], packages: tuple[str, ...]) -> str:
    (script,) = (
        str(step["run"])
        for step in job["steps"]
        if all(package in str(step.get("run", "")) for package in packages)
    )
    return script


def install_flags(script: str) -> set[str]:
    """The long options of the script's `apt-get install`s, apart from staying offline."""
    return {
        word
        for line in script.splitlines()
        if "apt-get install" in line
        for word in line.split()
        if word.startswith("--") and word != "--no-download"
    }


@pytest.mark.parametrize(
    ("job", "refresh", "packages"),
    [("python-tests", "engine", DOCUMENT_TOOLS), ("real-app", "real-app", APP_LIBRARIES)],
)
def test_a_ci_job_installs_its_apt_packages_from_kept_lists_before_the_mirror(
    job: str, refresh: str, packages: tuple[str, ...]
) -> None:
    # Ubuntu's mirror served its 40 MB of package lists at 280-490 kB/s on 2026-11-26 and 27,
    # which took a shard's setup past its budget with every package already kept (ESO-577), and
    # at 78 kB/s on 2026-11-29, which failed real-app on every PR for 45 minutes (ESO-610).
    install = apt_install(ci_jobs()[job], packages)
    kept_on_main = apt_install(jobs_of(CACHES)[refresh], packages)

    assert KEPT_LISTS in kept(install) and kept(install) == kept(kept_on_main)
    # Main keeps what the job would fetch: the packages a different install would choose aren't.
    assert install_flags(install) == install_flags(kept_on_main)
    # Under `bash -e`, only the body of an `if` still stops the step when the mirror fails.
    assert "if ! sudo apt-get install -y --no-download" in install
    assert install.index("--no-download") < install.index("apt-get update")
    # Main refreshes the kept lists every day.
    assert "apt-get update" in kept_on_main and "--no-download" not in kept_on_main


def test_the_evidence_check_reads_a_queued_prs_description_from_github() -> None:
    # The queue's event carries no PR, so the check looks up the PR its queued branch names.
    queued = [
        step
        for step in jobs_of(WORKFLOWS / "pr-evidence.yml")["evidence"]["steps"]
        if step.get("if") == "github.event_name == 'merge_group'"
    ]
    assert queued
    assert "merge_group.head_ref" in json.dumps(queued)


def test_evidence_runs_without_waiting_for_the_upload_movers_runner() -> None:
    jobs = jobs_of(WORKFLOWS / "pr-evidence.yml")
    evidence = jobs["evidence"]
    assert set(jobs) == {"evidence", "move-uploads"}
    assert "needs" not in evidence
    assert evidence["runs-on"] == SMALL_JOBS_RUN_ON
    [route] = [step for step in evidence["steps"] if step.get("id") == "route"]
    assert route["if"] == "${{ github.event_name == 'pull_request' && vars.OWN_RUNNERS == 'on' }}"
    assert route["continue-on-error"] is True
    assert route["env"] == {**ci_jobs()["changes"]["steps"][-1]["env"], "SHARDS": "[]"}
    assert evidence["outputs"]["machine"] == "${{ steps.route.outputs.machine }}"
    assert jobs["move-uploads"]["needs"] == "evidence"


def test_merged_prs_never_share_a_pr_check_run_group() -> None:
    # A merged PR's description edit runs with the base branch as its ref; grouping by ref would
    # let one merged PR's run cancel another's.
    group = yaml.safe_load((WORKFLOWS / "pr-evidence.yml").read_text())["concurrency"]["group"]

    assert "github.event.pull_request.number" in group


def test_each_ci_test_job_runs_by_what_changes_says() -> None:
    jobs = ci_jobs()

    assert set(jobs["changes"]["outputs"]) == {
        *JOBS,
        *SUITES,
        "python-tests-shards",
        "machine",
        "shard-times",
    }
    for job in JOBS:
        assert jobs[job]["needs"] == "changes", job


def test_the_engine_test_shards_run_what_changes_planned() -> None:
    # On a pull request, only the test files its change reaches (scripts/selected_tests.py).
    job = ci_jobs()["python-tests"]
    tests = next(step for step in job["steps"] if "python-tests" in step.get("run", ""))

    assert job["strategy"]["matrix"] == {
        "include": "${{ fromJSON(needs.changes.outputs.python-tests-shards) }}"
    }
    assert tests["env"]["TESTS"] == "${{ matrix.tests }}"
    assert "$TESTS" in tests["run"].split()


def test_the_selection_reads_every_python_file_and_the_times_it_deals_shards_by() -> None:
    checkout = ci_jobs()["changes"]["steps"][0]["with"]

    assert set(checkout["sparse-checkout"].split()) == {"*.py", "/tests/durations.json"}


def test_the_ci_check_job_waits_on_every_other_job() -> None:
    # A merge waits on `check` alone, so a job it doesn't wait on could fail unseen.
    jobs = ci_jobs()

    assert set(jobs["check"]["needs"]) == set(jobs) - {"check"}


def test_the_cloud_computer_suite_joins_the_required_merge_queue_check() -> None:
    call = ci_jobs()["cloud-computer"]
    workflow = WORKFLOWS / "cloud-computer.yml"

    assert call["uses"] == "./.github/workflows/cloud-computer.yml"
    assert call["needs"] == "changes"
    assert set(triggers(workflow)) == {"pull_request", "workflow_call"}
    assert jobs_of(workflow)["service"]["strategy"]["matrix"] == {"shard": [1, 2, 3]}
    assert jobs_of(workflow)["conformance"]["steps"][-1]["run"].endswith("in-docker.sh --system")


@pytest.mark.parametrize("suite", ["cloud-computer", "mac-commands", "windows-desktop"])
def test_a_suites_paths_are_the_ones_its_own_workflow_runs_on(suite: str) -> None:
    paths = triggers(WORKFLOWS / f"{suite}.yml")["pull_request"]["paths"]
    assert sorted(SUITES[suite]) == sorted(path.removesuffix("**") for path in paths)


def test_a_pr_runs_the_desktops_suite_on_windows_when_the_desktop_or_a_file_it_reads_changes() -> (
    None
):
    workflow = WORKFLOWS / "windows-desktop.yml"
    paths = {path.removesuffix("**") for path in triggers(workflow)["pull_request"]["paths"]}
    [job] = jobs_of(workflow).values()

    assert {"desktop/", *READ_BY_DESKTOP} <= paths
    assert job["runs-on"] == "windows-latest"
    assert job["steps"][-1] == {
        "run": "bun run test",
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


def test_the_queue_says_which_suites_its_change_reaches() -> None:
    assert ci_jobs()["changes"]["outputs"]["cloud-computer"] == (
        "${{ steps.pick.outputs.cloud-computer }}"
    )
    pick = next(step for step in ci_jobs()["changes"]["steps"] if step.get("id") == "pick")
    assert pick["env"]["MERGE_BASE"] == "${{ github.event.merge_group.base_sha }}"


def test_a_change_breaking_many_engine_tests_stops_its_shard_before_the_job_times_out() -> None:
    # A failing wait lasts the hang guard, so a shard of failures one after another would run past
    # the job's timeout and lose the failures it found. The job's setup and the shard's normal run
    # take up to ten minutes of it.
    setup_and_run = 10
    jobs = ci_jobs()
    check = (ROOT / "scripts" / "check").read_text()
    tests = re.search(r"^python_tests\(\) \{\n(.*?)^\}", check, re.M | re.S)
    assert tests is not None
    stops_after = re.search(r"--maxfail=(\d+)", tests.group(1))

    assert stops_after is not None
    failing = int(stops_after.group(1)) * HANG_GUARD / 60
    assert failing < jobs["python-tests"]["timeout-minutes"] - setup_and_run


def test_the_desktops_types_lint_and_builds_run_beside_its_test_shards_not_before_one() -> None:
    # Run before a test shard, they would make that shard's job ci's slowest.
    checks = [entry["check"] for entry in ci_jobs()["desktop"]["strategy"]["matrix"]["include"]]
    shards = [check for check in checks if check not in ("desktop-static", "desktop-builds")]

    assert checks.count("desktop-static") == 1
    assert checks.count("desktop-builds") == 1
    assert shards == [f"desktop-tests --shard={i}/{len(shards)}" for i in range(1, len(shards) + 1)]


def test_real_app_uploads_only_the_smoke_evidence_and_logs() -> None:
    steps = ci_jobs()["real-app"]["steps"]
    upload = next(step for step in steps if step.get("with", {}).get("name") == "real-app-evidence")
    options = upload["with"]

    assert any(step.get("id") == "timing_test" and "smoke.sh" in step["run"] for step in steps)
    assert options["include-hidden-files"] is True
    assert set(options["path"].splitlines()) == {
        ".verify/*/evidence/smoke/*.png",
        ".verify/*/evidence/smoke/*.aria.txt",
        ".verify/*/logs/*.log",
    }
    expected_when_missing = "${{ steps.timing_test.outcome == 'success' && 'error' || 'ignore' }}"
    assert options["if-no-files-found"] == expected_when_missing


def test_the_gate_checks_the_desktops_test_shards_ran_every_test_file() -> None:
    desktop = ci_jobs()["desktop"]
    include = desktop["strategy"]["matrix"]["include"]
    assert [entry.get("shard") for entry in include] == [None, None, *range(1, len(include) - 1)]
    tests = next(step for step in desktop["steps"] if "scripts/check" in step.get("run", ""))
    kept = next(step for step in desktop["steps"] if "upload-artifact" in step.get("uses", ""))
    assert "desktop-junit" in tests["env"]["TEST_JUNIT_DIR"]
    assert kept["if"] == "${{ matrix.shard }}"
    assert kept["with"]["path"] == "${{ runner.temp }}/desktop-junit"

    steps = ci_jobs()["check"]["steps"]
    fetched = next(step for step in steps if "download-artifact" in step.get("uses", ""))
    checked = next(step for step in steps if "desktop_shards_ran.py" in step.get("run", ""))
    name = kept["with"]["name"].replace("${{ matrix.shard }}", "3")
    assert fnmatch.fnmatch(name, fetched["with"]["pattern"])
    assert fetched["with"]["path"] == "${{ runner.temp }}/desktop-junit"
    assert '"$RUNNER_TEMP/desktop-junit"' in checked["run"]
    node = next(step for step in steps if "setup-node" in step.get("uses", ""))
    desktop_ready = "!cancelled() && steps.gate_files.outcome == 'success'"
    assert node["if"] == "${{ " + desktop_ready + " && needs.desktop.result == 'success' }}"
    assert fetched["if"] == "${{ !cancelled() && steps.desktop_node.outcome == 'success' }}"
    assert checked["if"] == "${{ !cancelled() && steps.desktop_reports.outcome == 'success' }}"


def test_main_keeps_the_times_of_every_merge_for_the_runs_after_it() -> None:
    # Every push to main, whatever it changed: each merge's queue run measured every test file.
    [job] = jobs_of(TIMES).values()
    runs = " ".join(str(step.get("run", "")) for step in job["steps"])

    assert triggers(TIMES)["push"] == {"branches": ["main"]}
    assert "durations_from_ci.py" in runs and "shard_times.py keep" in runs
    assert cache_steps(job["steps"]) == {("test-times", "test-times-${{ github.run_id }}")}
    assert job["runs-on"] == SMALL_JOBS_RUN_ON


def test_changes_hands_every_shard_the_newest_times_kept_or_says_it_has_none() -> None:
    job = ci_jobs()["changes"]
    steps = job["steps"]
    restore = next(s for s in steps if str(s.get("uses", "")).startswith("actions/cache/restore@"))
    chosen = next(s for s in steps if "shard_times.py chosen" in str(s.get("run", "")))
    handed = next(s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact"))
    pick = next(s for s in steps if s.get("id") == "pick")

    # A key no run matches, so the newest kept by its prefix.
    assert restore["with"]["restore-keys"] == "test-times-"
    assert "cache-matched-key" in chosen["env"]["MATCHED"]
    assert handed["with"]["name"] == SHARD_TIMES and handed["with"]["path"] == "test-times"
    assert job["outputs"]["shard-times"] == f"${{{{ steps.{chosen['id']}.outputs.times }}}}"
    # The selection plans the shards by the same times the shards deal by.
    assert steps.index(chosen) < steps.index(pick)


def test_every_test_shard_deals_by_the_times_changes_handed_it() -> None:
    # One run's shards must deal by one set of times, or a file could fall between two shards'
    # deals, or into both.
    jobs = ci_jobs()
    shards = {"python-tests": jobs["python-tests"], "desktop": jobs["desktop"]}
    for name, job in shards.items():
        steps = job["steps"]
        used = next(i for i, s in enumerate(steps) if "shard_times.py use" in str(s.get("run", "")))
        tests = next(i for i, s in enumerate(steps) if "scripts/check" in str(s.get("run", "")))
        assert steps[used]["env"]["SHARD_TIMES"] == "${{ needs.changes.outputs.shard-times }}"
        assert used < tests, name


def test_each_engine_test_shard_keeps_the_times_durations_from_ci_reads() -> None:
    job = ci_jobs()["python-tests"]
    kept = next(step["with"] for step in job["steps"] if "upload-artifact" in step.get("uses", ""))

    tests = next(step["run"] for step in job["steps"] if "python-tests" in step.get("run", ""))

    # A flag of the check, not PYTEST_ADDOPTS: a test that runs pytest in a scratch repo would
    # inherit it, and that repo's pytest knows no such option.
    assert "--record-durations" in tests.split()
    assert "--record-durations" not in job["env"]["PYTEST_ADDOPTS"]
    assert kept["path"] == "tests/durations.json"
    assert fnmatch.fnmatch(kept["name"].replace("${{ matrix.shard }}", "3"), ARTIFACTS)


# ci.yml's other Linux checks that run on our own machine while it is up, and the GitHub
# machine each takes when it is down or the routing is switched off.
ON_OWN = {
    "python-static": "ubuntu-24.04",
    "desktop": "ubuntu-24.04",
    "real-app": "ubuntu-24.04",
    "formal": "ubuntu-24.04",
}
ON_MACHINE = "needs.changes.outputs.machine"


# The other workflows' jobs on our own machine while it is up, each routed by its workflow's
# `where` job, and the GitHub machine each takes when it is down.
ROUTED_BY_WHERE = {
    ("cloud-computer.yml", "service"): "ubuntu-24.04",
}
WHERE_MACHINE = "needs.where.outputs.machine"


def test_a_sparse_checkout_holds_every_script_its_scripts_import() -> None:
    # A job that checks out a few scripts fails at its import of one left out.
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        for name, job in jobs_of(workflow).items():
            for step in job.get("steps", []):
                listed = str(step.get("with", {}).get("sparse-checkout", "")).split()
                scripts = [path for path in listed if re.fullmatch(r"scripts/\w+\.py", path)]
                for script in scripts:
                    for node in ast.walk(ast.parse((ROOT / script).read_text())):
                        modules = (
                            [alias.name for alias in node.names]
                            if isinstance(node, ast.Import)
                            else [node.module or ""]
                            if isinstance(node, ast.ImportFrom)
                            else []
                        )
                        for module in modules:
                            if (ROOT / "scripts" / f"{module}.py").is_file():
                                assert f"scripts/{module}.py" in listed, (
                                    workflow.name,
                                    name,
                                    script,
                                )


DESKTOP_PACKAGES = "./.github/actions/desktop-packages"


def test_no_workflow_installs_or_runs_the_desktops_packages_with_npm() -> None:
    # Bun installs them from bun.lock and runs their scripts; npm would read no lockfile at all.
    for workflow in sorted(WORKFLOWS.glob("*.yml")):
        for name, job in jobs_of(workflow).items():
            for step in job.get("steps", []):
                where = f"{step.get('run', '')} {step.get('working-directory', '')}"
                if "desktop" in where:
                    assert not re.search(r"\b(npm|npx)\b", where), (workflow.name, name, step)
                assert step.get("with", {}).get("cache") != "npm", (workflow.name, name)


def test_each_job_with_the_desktops_packages_installs_them_through_one_action() -> None:
    uses = [
        (workflow.name, name, step.get("with", {}))
        for workflow in sorted(WORKFLOWS.glob("*.yml"))
        for name, job in jobs_of(workflow).items()
        for step in job.get("steps", [])
        if step.get("uses") == DESKTOP_PACKAGES
    ]

    assert {(workflow, name) for workflow, name, _ in uses} == {
        ("ci.yml", "python-tests"),
        ("ci.yml", "desktop"),
        ("ci.yml", "real-app"),
        ("desktop-release.yml", "build"),
        ("explore.yml", "explore"),
        ("mac-commands.yml", "box"),
        ("windows-desktop.yml", "tests"),
        # Main's copy of the packages every PR and queue run restores.
        ("main-caches.yml", "desktop"),
    }
    # The release signs what it builds, so it takes nothing a cache kept.
    assert [kept for workflow, _, kept in uses if workflow == "desktop-release.yml"] == [
        {"kept": False}
    ]


def test_the_desktops_packages_come_from_the_frozen_lockfile_and_are_kept_before_a_job_runs() -> (
    None
):
    action = yaml.safe_load((ROOT / DESKTOP_PACKAGES / "action.yml").read_text())
    steps = cast(list[dict[str, Any]], action["runs"]["steps"])
    [install] = [i for i, step in enumerate(steps) if "bun install" in step.get("run", "")]
    restore = next(i for i, step in enumerate(steps) if step.get("id") == "packages")
    save = next(
        i
        for i, step in enumerate(steps)
        if "cache/save" in step.get("uses", "") and "node_modules" in step["with"]["path"]
    )

    assert "--frozen-lockfile" in steps[install]["run"].split()
    assert "hashFiles('desktop/bun.lock'" in steps[restore]["with"]["key"]
    # Saved straight after the install, as the last step: nothing a job runs is in it.
    assert restore < install < save == len(steps) - 1


def test_the_desktop_names_the_one_bun_the_repo_pins() -> None:
    pinned = subprocess.run(
        ["node", str(ROOT / "scripts" / "install-bun.mjs"), "--version"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    desktop = json.loads((ROOT / "desktop" / "package.json").read_text())

    assert desktop["packageManager"] == f"bun@{pinned}"


# Checks kept on GitHub's machines that name them otherwise, each for the reason its workflow gives.
ON_GITHUB = {
    ("cloud-computer.yml", "conformance"): "ubuntu-22.04",
    ("cloud-computer.yml", "coding-conformance"): "ubuntu-22.04",
    # Each chip on its own GitHub machine (tests/scripts/test_docker_image_workflows.py).
    ("docker-image.yml", "build"): "${{ matrix.runner }}",
    # Each PC chip on its own GitHub machine, x64 and ARM (windows-engine.yml).
    ("windows-engine.yml", "engine"): "${{ matrix.runner }}",
}


def test_a_pull_requests_linux_checks_run_on_githubs_machines() -> None:
    # ci.yml's header says why; the Mac and Windows checks keep GitHub's machines.
    checked = [w for w in sorted(WORKFLOWS.glob("*.yml")) if "pull_request" in triggers(w)]

    for workflow in checked:
        for name, job in jobs_of(workflow).items():
            if "uses" in job:
                assert job["if"] == PR_CHECKS_RUN_WHEN[workflow.name, name]
                continue
            runs_on = job["runs-on"]
            if (workflow.name, name) == ("ci.yml", "python-tests"):
                # Unless own_runners routed the shard to our own machine.
                assert runs_on == "${{ matrix.runs-on || 'ubuntu-24.04' }}"
            elif workflow.name == "ci.yml" and name in ON_OWN:
                assert runs_on == f"${{{{ {ON_MACHINE} || '{ON_OWN[name]}' }}}}", name
            elif (workflow.name, name) in ON_OWN_FIRST:
                assert runs_on == SMALL_JOBS_RUN_ON, (workflow.name, name)
            elif (workflow.name, name) == ("pr-evidence.yml", "move-uploads"):
                assert runs_on == "${{ needs.evidence.outputs.machine || 'ubuntu-24.04' }}"
            elif (workflow.name, name) in ROUTED_BY_WHERE:
                fallback = ROUTED_BY_WHERE[workflow.name, name]
                assert runs_on == f"${{{{ {WHERE_MACHINE} || '{fallback}' }}}}", name
            elif (workflow.name, name) in ON_GITHUB:
                assert runs_on == ON_GITHUB[workflow.name, name], (workflow.name, name)
            else:
                assert runs_on.startswith(("ubuntu-24.04", "macos-", "windows-")), (
                    workflow.name,
                    name,
                )


def test_the_cloud_computer_suite_drives_the_chrome_a_cloud_computer_installs() -> None:
    # A runner's own Chrome lags the stable one a cloud computer installs (a hosted runner's was
    # five versions behind), so the suite installs the current stable before it runs.
    steps = [
        step.get("run", "")
        for step in jobs_of(WORKFLOWS / "cloud-computer.yml")["service"]["steps"]
    ]
    installs = next(i for i, run in enumerate(steps) if "google-chrome-stable" in run)
    tests = next(i for i, run in enumerate(steps) if "scripts/check cloud-computer" in run)

    assert installs < tests
    assert "dl.google.com/linux/chrome/deb/ stable main" in steps[installs]


def test_the_mac_commands_check_runs_whenever_a_file_its_test_runs_changes() -> None:
    on = triggers(WORKFLOWS / "mac-commands.yml")
    assert set(on) == {"pull_request", "workflow_call"}
    loaded: set[Path] = set()
    waiting = [ROOT / "desktop" / "tests" / "main" / "mac-commands-box.test.ts"]
    while waiting:
        file = waiting.pop()
        loaded.add(file)
        if file.suffix != ".ts":
            continue
        # Relative imports that run; `import type` is gone once compiled.
        for found in re.finditer(
            r'^import (?!type )[^;]*?from "(\.[^"]+)"', file.read_text(), re.M
        ):
            named = (file.parent / found.group(1)).resolve()
            imported = named if named.suffix == ".json" else named.with_suffix(".ts")
            if imported not in loaded:
                waiting.append(imported)
    files = sorted(str(path.relative_to(ROOT)) for path in loaded)

    paths = on["pull_request"]["paths"]
    missing = [f for f in files if not any(fnmatch.fnmatch(f, path) for path in paths)]
    assert missing == []


def test_the_queue_calls_the_mac_commands_workflow() -> None:
    call = ci_jobs()["mac-commands"]
    workflow = WORKFLOWS / "mac-commands.yml"

    assert call["uses"] == "./.github/workflows/mac-commands.yml"
    assert call["needs"] == "changes"
    assert "workflow_call" in triggers(workflow)
    test = jobs_of(workflow)["box"]["steps"][-1]
    assert set(test["run"].split()[3:]) == {
        "tests/main/mac-commands-box.test.ts",
        "tests/main/coding-jobs-box.test.ts",
    }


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


def test_the_queue_calls_the_native_helper_workflow() -> None:
    call = ci_jobs()["native-helpers"]
    workflow = WORKFLOWS / "helpers.yml"

    assert call["uses"] == "./.github/workflows/helpers.yml"
    assert "needs" not in call
    assert "workflow_call" in triggers(workflow)
    assert set(jobs_of(workflow)) == {"mac", "windows", "windows-arm"}


def test_the_nightly_try_of_opencodes_next_build_blocks_nothing_and_stays_cheap() -> None:
    workflow = WORKFLOWS / "opencode-next.yml"
    [(name, job)] = jobs_of(workflow).items()
    steps = cast(list[dict[str, Any]], job["steps"])
    tried = next(i for i, step in enumerate(steps) if step.get("id") == "tried")
    conformance = next(step for step in steps if step.get("id") == "conformance")

    assert set(triggers(workflow)) == {"schedule", "workflow_dispatch"}, "never a PR's or main's"
    assert job["timeout-minutes"] <= 30, name
    # A night with no new `dev` build runs nothing past looking it up: each later step runs on a
    # build not yet tried, or only after the conformance ran on one.
    for step in steps[tried + 1 :]:
        runs_when = step["if"]
        assert (
            "steps.tried.outputs.cache-hit != 'true'" in runs_when
            or "steps.conformance.outcome ==" in runs_when
        ), step
    assert conformance["run"].endswith("in-docker.sh --only coding_job.py --agent atlas")


def test_picture_uploads_move_from_mains_workflow_and_only_the_mover_may_write() -> None:
    # A push runs the workflows in the pushed commit, and an upload holds pictures alone, so the
    # sweep runs main's on a schedule and on demand; a PR moves what its description links.
    sweep = WORKFLOWS / "evidence-uploads.yml"
    [mover] = jobs_of(sweep).values()
    on_a_pr = jobs_of(WORKFLOWS / "pr-evidence.yml")
    writes = {"contents": "write"}

    assert set(triggers(sweep)) == {"schedule", "workflow_dispatch"}
    assert mover["steps"][-1]["run"].endswith("scripts/move_evidence_uploads.py")
    assert on_a_pr["move-uploads"]["steps"][-1]["run"].endswith("uploads.py --linked")
    # GitHub keeps one waiting job per concurrency group and cancels the rest, so movers share
    # none; a mover that finds an upload already moved counts it as moved.
    assert "concurrency" not in mover and "concurrency" not in on_a_pr["move-uploads"]
    assert on_a_pr["move-uploads"]["permissions"] == writes
    others = [job for name, job in on_a_pr.items() if name != "move-uploads"]
    assert all(job.get("permissions") != writes for job in others)
    pr_evidence = yaml.safe_load((WORKFLOWS / "pr-evidence.yml").read_text())
    assert pr_evidence["permissions"] == {"contents": "read"}


def test_the_gate_holds_finished_jobs_to_their_budgets_even_after_another_failure() -> None:
    job = ci_jobs()["check"]
    steps = job["steps"]
    budgets = next(step for step in steps if step.get("name") == "every job within its budget")
    fetched = next(step for step in steps if "sparse-checkout" in step.get("with", {}))

    assert job["runs-on"] == "ubuntu-24.04"
    assert job["permissions"] == {"actions": "read", "contents": "read"}
    assert budgets["run"] == "python3 scripts/ci_budgets.py jobs"
    assert fetched["if"] == "${{ !cancelled() }}"
    assert budgets["if"] == "${{ !cancelled() && steps.gate_files.outcome == 'success' }}"
    assert steps.index(fetched) < steps.index(budgets)
    for path in (".github/ci-budgets.json", "scripts/ci_budgets.py", "scripts/ci_times.py"):
        assert path in fetched["with"]["sparse-checkout"]


def test_the_small_jobs_run_on_our_machine_and_a_forks_on_githubs() -> None:
    for workflow, name in ON_OWN_FIRST:
        assert jobs_of(WORKFLOWS / workflow)[name]["runs-on"] == SMALL_JOBS_RUN_ON, (workflow, name)
    assert "github.event.pull_request.head.repo.fork" in SMALL_JOBS_RUN_ON


@pytest.mark.parametrize("name", ["helpers.yml", "windows-desktop.yml", "windows-engine.yml"])
def test_the_windows_check_workflows_read_the_repository_and_write_nothing(name: str) -> None:
    workflow = yaml.safe_load((WORKFLOWS / name).read_text())

    assert workflow["permissions"] == {"contents": "read"}
    assert all("permissions" not in job for job in workflow["jobs"].values())
