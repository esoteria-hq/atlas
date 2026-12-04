"""Where a run's Linux checks run: on our own CI machine while it is up, however long its line,
else on GitHub-hosted runners (docs/adr/2026-11-28-a-run-waits-for-our-own-ci-machine.md,
docs/adr/2026-11-30-cis-other-linux-checks-run-on-our-own-ci-machine-too.md). ci.yml's `changes`
job runs this last, when the repository variable OWN_RUNNERS is `on`: the engine test shards it
gives the machine, and the jobs it names the machine for (`machine=`), run on the machine's
runner label and wait there for a slot.

The machine is up while one of its runners is online. A job that has waited for it longer than
STUCK while nothing runs on it means it is down though its runners still show online, and that
leaves the shards on GitHub-hosted runners.

A read that fails or is slow is asked again while there is time. A list of runners still
unread at DEADLINE, any other error or a missing token leaves every job on GitHub-hosted runners:
ci.yml takes the plan `pick` wrote. The job list is read only while the roster shows online runners
and none is busy. If that read fails, the runners' answer stands.

    python3 scripts/own_runners.py    reads SHARDS (the plan), GH_TOKEN, RUNNERS_TOKEN,
                                      HEAD_REPOSITORY and the run's own variables; writes
                                      `shards=` and, while the machine is up, `machine=` to
                                      $GITHUB_OUTPUT, never for a fork's pull request

Standard library only, so the job needs no install.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, datetime
from typing import Any

# The label our machine's runners carry (infra/ci-runner/setup.sh), and what a shard's name and
# its kept times' name say when it runs there: `python-tests (3/8 own)`, `engine-test-times-own-3`.
LABEL = "atlas-ci"
OWN = " own"
OWN_SHARD = "own-"
STUCK = 30.0
DEADLINE = 12.0
REQUEST_SECONDS = 3.0
RETRY_PAUSE = 0.5
API = "https://api.github.com"
WAITING = {"queued", "waiting", "pending", "requested"}

type Json = dict[str, Any]
type Get = Callable[[str, str], Json]
"""GitHub's answer to a path, asked with a token."""


def _time(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def _ours(job: Json) -> bool:
    return LABEL in job.get("labels", [])


def _runner_counts(runners: list[Json]) -> tuple[int, int, int]:
    ours = [runner for runner in runners if LABEL in {label["name"] for label in runner["labels"]}]
    online = [runner for runner in ours if runner["status"] == "online"]
    return len(ours), len(online), sum(1 for runner in online if runner["busy"])


def up(runners: list[Json], jobs: list[Json], now: datetime) -> tuple[bool, str]:
    """Whether the machine takes this run's shards, and why: `runners` as GitHub lists them,
    `jobs` those of every other ci.yml run."""
    total, online, busy = _runner_counts(runners)
    if not online:
        return False, f"none of its {total} runners is online"
    line = [job for job in jobs if _ours(job)]
    waiting = [job for job in line if job["status"] in WAITING]
    running = [job for job in line if job["status"] == "in_progress"]
    # Each counts the other's lag: a runner shows busy a moment after its job starts, or before.
    busy = max(busy, len(running))
    waited = max(((now - _time(job["created_at"])).total_seconds() for job in waiting), default=0)
    if waited > STUCK and not busy:
        return False, f"a job has waited {waited:.0f} s for it while nothing runs on it: it is down"
    return True, f"{online} of {total} runners online, {busy} busy, {len(waiting)} jobs waiting"


def routed(shards: list[dict[str, str]]) -> list[dict[str, str]]:
    """The plan with every shard on the machine."""
    return [
        shard | {"runs-on": LABEL, "name": shard["name"] + OWN, "shard": OWN_SHARD + shard["shard"]}
        for shard in shards
    ]


def _patient(get: Get, until: float) -> Get:
    """`get`, asked again after a slow answer, a lost connection or GitHub's own error, while
    another try fits before `until` (time.monotonic): one such read sent a whole run to Blacksmith
    (run 46247174739, 29 Nov). An answer GitHub means, a 403 for a wrong token, is never retried."""

    def asked(path: str, token: str) -> Json:
        while True:
            try:
                return get(path, token)
            except (TimeoutError, urllib.error.URLError) as error:
                if isinstance(error, urllib.error.HTTPError) and error.code < 500:
                    raise
                if time.monotonic() + RETRY_PAUSE + REQUEST_SECONDS > until:
                    raise
                time.sleep(RETRY_PAUSE)

    return asked


def _asked[K](
    pool: ThreadPoolExecutor, get: Get, paths: dict[K, tuple[str, str]], until: float
) -> dict[K, Json]:
    """Each path's answer, asked side by side with its token; TimeoutError past `until`."""
    futures = {key: pool.submit(get, path, token) for key, (path, token) in paths.items()}
    _, late = wait(futures.values(), timeout=max(0.0, until - time.monotonic()))
    if late:
        raise TimeoutError(f"GitHub didn't answer within {DEADLINE:.0f} s")
    return {key: future.result() for key, future in futures.items()}


def _line(
    pool: ThreadPoolExecutor, get: Get, token: str, repo: str, run: int, until: float
) -> list[Json]:
    """The jobs of ci.yml's other runs in progress or queued."""
    runs = f"repos/{repo}/actions/workflows/ci.yml/runs?per_page=100&status="
    listed = _asked(
        pool, get, {status: (runs + status, token) for status in ("in_progress", "queued")}, until
    )
    ids = {each["id"] for answer in listed.values() for each in answer["workflow_runs"]}
    paths = {
        each: (f"repos/{repo}/actions/runs/{each}/jobs?per_page=100", token) for each in ids - {run}
    }
    return [job for answer in _asked(pool, get, paths, until).values() for job in answer["jobs"]]


def choose(get: Get, tokens: Mapping[str, str], repo: str, run: int) -> tuple[bool, str]:
    """Read the runner roster, then check for stuck jobs only if its online slots look idle."""
    if not tokens["runners"]:
        raise ValueError("no OWN_RUNNERS_TOKEN secret to read the runners with")
    until = time.monotonic() + DEADLINE
    patient = _patient(get, until)
    pool = ThreadPoolExecutor(max_workers=16)
    try:
        path = f"repos/{repo}/actions/runners?per_page=100"
        answer = _asked(pool, patient, {path: (path, tokens["runners"])}, until)
        runners = answer[path]["runners"]
        total, online, busy = _runner_counts(runners)
        if not online:
            return False, f"none of its {total} runners is online"
        if busy:
            return True, f"{online} of {total} runners online, {busy} busy"
        try:
            others = _line(pool, patient, tokens["actions"], repo, run, until)
        except (OSError, ValueError, KeyError, TypeError) as error:
            taken, why = up(runners, [], datetime.now(UTC))
            return taken, f"{why}; the line of jobs went unread ({error or type(error).__name__})"
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return up(runners, others, datetime.now(UTC))


def _get(path: str, token: str) -> Json:
    request = urllib.request.Request(
        f"{API}/{path}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=REQUEST_SECONDS) as answer:
        return json.load(answer)


def main(get: Get = _get) -> int:
    env = os.environ
    shards: list[dict[str, str]] = json.loads(env["SHARDS"])
    head = env.get("HEAD_REPOSITORY", "")
    if head and head != env["GITHUB_REPOSITORY"]:
        print(f"own runners: a pull request from a fork ({head}) never runs on our machine")
        return 0
    tokens = {"runners": env.get("RUNNERS_TOKEN", ""), "actions": env.get("GH_TOKEN", "")}
    try:
        takes, why = choose(get, tokens, env["GITHUB_REPOSITORY"], int(env["GITHUB_RUN_ID"]))
    except (OSError, ValueError, KeyError, TypeError) as error:
        # urllib's errors and TimeoutError are OSErrors; a JSON one is a ValueError.
        print(f"::warning title=Own runners::{error}; every job runs on GitHub-hosted runners")
        return 0
    plan = routed(shards) if takes else shards
    own = sum(1 for shard in plan if "runs-on" in shard)
    others = "our machine" if takes else "GitHub-hosted runners"
    print(
        f"own runners: {why}; {own} of {len(plan)} engine test shards run on our machine, "
        f"and the other Linux checks on {others}"
    )
    output = env.get("GITHUB_OUTPUT")
    line = f"shards={json.dumps(plan)}\n" + (f"machine={LABEL}\n" if takes else "")
    if output:
        with open(output, "a") as file:
            file.write(line)
    else:
        sys.stdout.write(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
