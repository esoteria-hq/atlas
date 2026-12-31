"""CI's jobs on our own CI machine, on GitHub's when it is down
(docs/adr/2026-11-30-cis-other-linux-checks-run-on-our-own-ci-machine-too.md)."""

import fnmatch
from typing import Any

import own_runners
from ci_changes import other_jobs_for
from ci_jobs import JOBS
from durations_from_ci import ARTIFACTS, OWN_ARTIFACTS

from tests.scripts.test_ci_workflows import (
    AFTER_WHERE_SKIPS_A_DRAFT,
    DESKTOP_PACKAGES,
    ON_MACHINE,
    ON_OWN,
    PR_CHECKS_RUN_WHEN,
    ROUTED_BY_WHERE,
    SMALL_JOBS_RUN_ON,
    WORKFLOWS,
    ci_jobs,
    jobs_of,
)


def test_switched_off_or_failing_the_routing_leaves_every_engine_shard_on_github() -> None:
    jobs = ci_jobs()
    steps = jobs["changes"]["steps"]
    route = steps[-1]

    assert route["name"] == "route the jobs to our machine"
    assert route["if"] == "${{ vars.OWN_RUNNERS == 'on' }}"
    assert route["continue-on-error"] is True
    assert route["env"]["SHARDS"] == "${{ steps.pick.outputs.python-tests-shards }}"
    assert jobs["changes"]["outputs"]["python-tests-shards"] == (
        "${{ steps.route.outputs.shards || steps.pick.outputs.python-tests-shards }}"
    )
    assert jobs["changes"]["permissions"] == {"actions": "read", "contents": "read"}
    assert jobs["python-tests"]["runs-on"] == ("${{ matrix.runs-on || 'ubuntu-24.04' }}")
    assert jobs["changes"]["outputs"]["machine"] == "${{ steps.route.outputs.machine }}"


def test_the_other_linux_checks_run_where_changes_named_the_machine_else_on_githubs() -> None:
    jobs = ci_jobs()
    for name, fallback in ON_OWN.items():
        job = jobs[name]
        assert job["needs"] == "changes" or "changes" in job["needs"], name
        assert job["runs-on"] == f"${{{{ {ON_MACHINE} || '{fallback}' }}}}", name


def test_a_workflows_where_job_chooses_as_cis_routing_does() -> None:
    route = ci_jobs()["changes"]["steps"][-1]
    for workflow in sorted({each for each, _ in ROUTED_BY_WHERE}):
        where = jobs_of(WORKFLOWS / workflow)["where"]
        step = where["steps"][-1]

        assert where["runs-on"] == SMALL_JOBS_RUN_ON, workflow
        assert where["outputs"]["machine"] == "${{ steps.route.outputs.machine }}", workflow
        assert where["permissions"] == {"actions": "read", "contents": "read"}, workflow
        assert {k: step[k] for k in ("id", "if", "continue-on-error", "run")} == {
            k: route[k] for k in ("id", "if", "continue-on-error", "run")
        }, workflow
        assert step["env"] == {
            **route["env"],
            "SHARDS": "[]",
            "OTHER_JOBS": str(sent_the_machine(jobs_of(WORKFLOWS / workflow), "where")),
        }, workflow


def sent_the_machine(jobs: dict[str, Any], chooser: str) -> int:
    """How many jobs a run sends the machine once `chooser` names it: each of a matrix's."""
    sent = 0
    for job in jobs.values():
        if f"needs.{chooser}.outputs.machine" not in str(job.get("runs-on", "")):
            continue
        matrix = job.get("strategy", {}).get("matrix", {})
        sent += (
            len(matrix["include"])
            if "include" in matrix
            else max((len(values) for values in matrix.values()), default=1)
        )
    return sent


def test_a_run_asks_the_machine_for_room_for_every_job_it_sends_beside_its_shards() -> None:
    # The machine takes a run only when its free slots hold every job, so a count short of them
    # would send a run to wait for a slot, and one over them would keep it off a machine with room.
    route = ci_jobs()["changes"]["steps"][-1]

    assert route["env"]["OTHER_JOBS"] == "${{ steps.pick.outputs.other-jobs }}"
    assert other_jobs_for(dict.fromkeys(JOBS, True)) == sent_the_machine(ci_jobs(), "changes") == 16


def test_a_failed_where_still_runs_each_job_on_githubs_machines_never_skips_it() -> None:
    # A required check that is skipped counts as passed, so a broken `where` must not skip one.
    for workflow, name in ROUTED_BY_WHERE:
        job = jobs_of(WORKFLOWS / workflow)[name]

        assert job["needs"] == "where", name
        assert job["if"] == PR_CHECKS_RUN_WHEN.get((workflow, name), AFTER_WHERE_SKIPS_A_DRAFT), (
            name
        )


def test_a_check_on_our_own_machine_skips_what_needs_root_or_githubs_caches() -> None:
    for name in ON_OWN:
        for step in ci_jobs()[name]["steps"]:
            uses = str(step.get("uses", ""))
            if "sudo " in step.get("run", "") or uses.startswith("actions/cache"):
                assert step["if"] == f"${{{{ !{ON_MACHINE} }}}}", (name, step)
            if uses == DESKTOP_PACKAGES:
                assert step["with"]["kept"] == f"${{{{ !{ON_MACHINE} }}}}", name


def test_a_shard_on_our_own_machine_skips_what_needs_root_or_githubs_caches() -> None:
    steps = ci_jobs()["python-tests"]["steps"]
    hosted_only = [
        step
        for step in steps
        if "sudo " in step.get("run", "") or str(step.get("uses", "")).startswith("actions/cache@")
    ]
    packages = next(step for step in steps if step.get("uses") == DESKTOP_PACKAGES)
    kept = next(step for step in steps if ".pytest_cache/d/skill-admissions" in step.get("run", ""))
    times = next(s for s in steps if "upload-artifact" in s.get("uses", ""))["with"]["name"]

    assert len(hosted_only) == 3
    assert all(
        step["if"]
        in {"${{ !matrix.runs-on }}", "${{ !matrix.runs-on && matrix.doc_tools != 'false' }}"}
        for step in hosted_only
    )
    assert packages["with"]["kept"] == "${{ !matrix.runs-on }}"
    assert kept["if"] == "${{ matrix.runs-on }}"
    own = times.replace("${{ matrix.shard }}", own_runners.OWN_SHARD + "3")
    assert own.startswith(OWN_ARTIFACTS) and fnmatch.fnmatch(own, ARTIFACTS)


def test_every_routing_step_says_which_repository_the_pull_request_came_from() -> None:
    routing = [
        (workflow.name, step)
        for workflow in sorted(WORKFLOWS.glob("*.yml"))
        for job in jobs_of(workflow).values()
        for step in job.get("steps", [])
        if step.get("run") == "python3 scripts/own_runners.py"
    ]

    assert len(routing) == 3
    for name, step in routing:
        assert (
            step["env"].get("HEAD_REPOSITORY")
            == "${{ github.event.pull_request.head.repo.full_name }}"
        ), f"{name}: a fork's pull request must never reach our machine"
