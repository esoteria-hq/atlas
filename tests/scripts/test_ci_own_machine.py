"""CI's jobs on our own CI machine: each runs there while the machine is up, on its Blacksmith
runner when it is down or the routing fails, and skips there what needs root or Blacksmith's
caches (scripts/own_runners.py,
docs/adr/2026-11-30-cis-other-linux-checks-run-on-our-own-ci-machine-too.md)."""

import fnmatch

import own_runners
from durations_from_ci import ARTIFACTS, OWN_ARTIFACTS

from tests.scripts.test_ci_workflows import (
    AFTER_WHERE_SKIPS_A_DRAFT,
    DESKTOP_PACKAGES,
    ON_MACHINE,
    ON_OWN,
    PR_CHECKS_RUN_WHEN,
    ROUTED_BY_WHERE,
    WORKFLOWS,
    ci_jobs,
    jobs_of,
)


def test_switched_off_or_failing_the_routing_leaves_every_engine_shard_on_blacksmith() -> None:
    # The variable unset, or the step failing, writes no route: `pick`'s plan stands, and a shard
    # with no `runs-on` of its own runs where every shard ran before (scripts/own_runners.py).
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
    assert jobs["python-tests"]["runs-on"] == (
        "${{ matrix.runs-on || 'blacksmith-8vcpu-ubuntu-2404' }}"
    )
    assert jobs["changes"]["outputs"]["machine"] == "${{ steps.route.outputs.machine }}"


def test_the_other_linux_checks_run_where_changes_named_the_machine_else_on_blacksmith() -> None:
    jobs = ci_jobs()
    for name, blacksmith in ON_OWN.items():
        job = jobs[name]
        assert job["needs"] == "changes" or "changes" in job["needs"], name
        assert job["runs-on"] == f"${{{{ {ON_MACHINE} || '{blacksmith}' }}}}", name


def test_a_workflows_where_job_chooses_as_cis_routing_does() -> None:
    route = ci_jobs()["changes"]["steps"][-1]
    for workflow in sorted({each for each, _ in ROUTED_BY_WHERE}):
        where = jobs_of(WORKFLOWS / workflow)["where"]
        step = where["steps"][-1]

        assert where["runs-on"] == "blacksmith-2vcpu-ubuntu-2404", workflow
        assert where["outputs"]["machine"] == "${{ steps.route.outputs.machine }}", workflow
        assert where["permissions"] == {"actions": "read", "contents": "read"}, workflow
        assert {k: step[k] for k in ("id", "if", "continue-on-error", "run")} == {
            k: route[k] for k in ("id", "if", "continue-on-error", "run")
        }, workflow
        assert step["env"] == {**route["env"], "SHARDS": "[]"}, workflow


def test_a_failed_where_still_runs_each_job_on_blacksmith_never_skips_it() -> None:
    # A required check that is skipped counts as passed, so a broken `where` must not skip one.
    for workflow, name in ROUTED_BY_WHERE:
        job = jobs_of(WORKFLOWS / workflow)[name]

        assert job["needs"] == "where", name
        assert job["if"] == PR_CHECKS_RUN_WHEN.get((workflow, name), AFTER_WHERE_SKIPS_A_DRAFT), (
            name
        )


def test_a_check_on_our_own_machine_skips_what_needs_root_or_blacksmiths_caches() -> None:
    # As an engine shard does: no sudo there, and actions/cache reaches GitHub's store, not the
    # one main keeps on Blacksmith. The machine has the packages and keeps its caches on its disk.
    for name in ON_OWN:
        for step in ci_jobs()[name]["steps"]:
            uses = str(step.get("uses", ""))
            if "sudo " in step.get("run", "") or uses.startswith("actions/cache"):
                assert step["if"] == f"${{{{ !{ON_MACHINE} }}}}", (name, step)
            if uses == DESKTOP_PACKAGES:
                assert step["with"]["kept"] == f"${{{{ !{ON_MACHINE} }}}}", name


def test_a_shard_on_our_own_machine_skips_what_needs_root_or_blacksmiths_caches() -> None:
    # Its runners have no sudo, and actions/cache there reaches GitHub's store, where main keeps
    # nothing: the machine has the packages installed and keeps its caches on its own disk.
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
    assert all(step["if"] == "${{ !matrix.runs-on }}" for step in hosted_only)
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
