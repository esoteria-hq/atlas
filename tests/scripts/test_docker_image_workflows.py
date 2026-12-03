"""Atlas's Docker image in CI: a pull request that touches it builds it on each chip's own GitHub
machine and starts it once, and never logs in or pushes; only a published release on main
publishes it, both chips under one name at ghcr.io/esoteria-hq/atlas, and only the jobs that push
may write packages. The Dockerfile pins each base by digest and runs Atlas as a user of its own."""

import re
from pathlib import Path
from typing import Any, cast

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
PULL_REQUESTS = WORKFLOWS / "docker-image.yml"
RELEASES = WORKFLOWS / "docker-release.yml"
IMAGE = "ghcr.io/esoteria-hq/atlas"
CHIPS = {("linux/amd64", "ubuntu-24.04"), ("linux/arm64", "ubuntu-24.04-arm")}
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


def workflow(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], yaml.safe_load(path.read_text()))


def triggers(path: Path) -> dict[str, Any]:
    # YAML 1.1 reads the bare key `on` as true.
    return cast(dict[Any, Any], workflow(path))[True]


def steps(job: dict[str, Any]) -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], job["steps"])


def uses(job: dict[str, Any], action: str) -> list[dict[str, Any]]:
    return [step for step in steps(job) if str(step.get("uses", "")).startswith(action + "@")]


def chips(job: dict[str, Any]) -> set[tuple[str, str]]:
    return {(chip["platform"], chip["runner"]) for chip in job["strategy"]["matrix"]["include"]}


def test_a_pull_request_builds_each_chip_on_its_own_machine_and_starts_it_once() -> None:
    on = triggers(PULL_REQUESTS)
    jobs = workflow(PULL_REQUESTS)["jobs"]

    assert set(on) == {"pull_request"}
    for watched in ("Dockerfile", ".dockerignore", "scripts/docker/**", "scripts/install.sh"):
        assert watched in on["pull_request"]["paths"], watched
    [build] = jobs.values()
    assert chips(build) == CHIPS
    assert build["runs-on"] == "${{ matrix.runner }}"
    [built] = uses(build, "docker/build-push-action")
    assert built["with"]["platforms"] == "${{ matrix.platform }}"
    assert built["with"]["load"] is True and built["with"].get("push", False) is False
    smoke = [
        i for i, step in enumerate(steps(build)) if "scripts/docker/smoke.sh" in step.get("run", "")
    ]
    assert smoke and smoke[0] > steps(build).index(built)


def test_a_pull_request_never_logs_in_pushes_or_writes_packages() -> None:
    document = workflow(PULL_REQUESTS)
    text = PULL_REQUESTS.read_text()

    assert document["permissions"] == {"contents": "read"}
    for job in document["jobs"].values():
        assert "permissions" not in job
        assert not uses(job, "docker/login-action")
    assert "push=true" not in text and "imagetools create" not in text


def test_only_a_published_release_publishes_both_chips_under_one_name() -> None:
    document = workflow(RELEASES)
    jobs = document["jobs"]

    assert triggers(RELEASES) == {"release": {"types": ["published"]}}
    assert document["permissions"] == {"contents": "read"}
    build, publish = jobs["build"], jobs["publish"]
    assert chips(build) == CHIPS
    assert publish["needs"] == "build"
    for job in (build, publish):
        assert job["permissions"] == {"contents": "read", "packages": "write"}
        [login] = uses(job, "docker/login-action")
        assert login["with"]["registry"] == "ghcr.io"
    assert document["env"]["IMAGE"] == IMAGE
    [pushed] = [
        s
        for s in uses(build, "docker/build-push-action")
        if "push=true" in s["with"].get("outputs", "")
    ]
    assert "push-by-digest=true" in pushed["with"]["outputs"]
    assert any("imagetools create" in step.get("run", "") for step in steps(publish))


def test_a_release_pushes_nothing_until_its_tag_is_on_main_and_its_image_has_started() -> None:
    build = workflow(RELEASES)["jobs"]["build"]
    order = steps(build)
    [checkout] = uses(build, "actions/checkout")
    on_main = next(
        i for i, s in enumerate(order) if "--is-ancestor HEAD origin/main" in s.get("run", "")
    )
    smoke = next(i for i, s in enumerate(order) if "scripts/docker/smoke.sh" in s.get("run", ""))
    [login] = uses(build, "docker/login-action")
    [pushed] = [
        s
        for s in uses(build, "docker/build-push-action")
        if "push=true" in s["with"].get("outputs", "")
    ]

    assert checkout["with"]["fetch-depth"] == 0
    assert on_main < order.index(login) and smoke < order.index(login) < order.index(pushed)


def test_every_action_the_image_workflows_use_is_pinned_by_its_commit() -> None:
    for path in (PULL_REQUESTS, RELEASES):
        for job in workflow(path)["jobs"].values():
            for step in steps(job):
                if "uses" in step:
                    assert PINNED.match(step["uses"]), (path.name, step["uses"])


def test_the_dockerfile_pins_each_base_by_digest_and_runs_atlas_as_its_own_user() -> None:
    lines = (ROOT / "Dockerfile").read_text().splitlines()
    bases = [line.split()[1] for line in lines if line.startswith("FROM ")]
    users = [line.split()[1] for line in lines if line.startswith("USER ")]

    assert bases and all(re.search(r"@sha256:[0-9a-f]{64}$", base) for base in bases), bases
    assert users[-1] == "atlas"
    assert 'ENTRYPOINT ["/usr/bin/tini", "-g", "--"]' in lines
    assert 'CMD ["atlas-start"]' in lines
    assert 'VOLUME ["/data"]' in lines
