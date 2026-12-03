"""CI's jobs on our own CI machine: each runs there while the machine is up, on its Blacksmith
runner when it is down or the routing fails, and skips there what needs root or Blacksmith's
caches (scripts/own_runners.py,
docs/adr/2026-11-30-cis-other-linux-checks-run-on-our-own-ci-machine-too.md)."""

import fnmatch
from typing import Any, cast

import own_runners
import pytest
import yaml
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


def cloud_config(tmp_path: Path, apt: str) -> dict[str, Any]:
    """The cloud-config `vm.sh up` gives the machine, rendered from the script's own text with
    `apt` as its proxy block (empty when the package cache doesn't answer)."""
    template = VM.read_text().split('cat > "$here/user-data" <<EOF\n', 1)[1].split("\nEOF\n", 1)[0]
    (tmp_path / "key.pub").write_text("ssh-ed25519 AAAA ci\n")
    rendered = subprocess.run(
        ["bash", "-c", f"cat <<EOF\n{template}\nEOF\n"],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "here": str(tmp_path), "apt": apt},
        check=True,
    )
    return cast(dict[str, Any], yaml.safe_load(rendered.stdout))


@pytest.mark.parametrize(
    "apt",
    ["", "apt:\n  proxy: http://10.0.2.2:3142"],
    ids=["from the mirror", "through the package cache"],
)
def test_the_virtual_machines_apt_retries_a_failed_fetch_at_once(tmp_path: Path, apt: str) -> None:
    config = cloud_config(tmp_path, apt)
    apt_conf = [str(config.get("apt", {}).get("conf", ""))] + [
        str(each["content"])
        for each in config.get("write_files", [])
        if str(each["path"]).startswith("/etc/apt/apt.conf.d/")
    ]

    assert any('Acquire::Retries::Delay "false";' in each for each in apt_conf), (
        "noble's apt waits forever when a retry it put off meets a changed InRelease "
        "(LP #2003851), so one bad reply from the cache or a mirror held the job 30 minutes"
    )
    assert ("proxy" in config.get("apt", {})) == bool(apt), "the cache is used only when it answers"


def test_the_virtual_machines_up_line_shows_the_apt_retry_setting_it_runs_with() -> None:
    up_line = next(line for line in VM.read_text().splitlines() if 'echo "vm: up' in line)

    assert "apt-config dump Acquire::Retries::Delay" in up_line, (
        "the job's log proves the setting is in force inside the machine"
    )
