"""Recorded GitHub answers for pr-wait (.claude/skills/full-send/scripts/pr-wait), and a
watcher that polls them, for test_pr_wait.py."""

import importlib.util
import json
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[2] / ".claude" / "skills" / "full-send" / "scripts" / "pr-wait"
)
REPO = "esoteria-hq/atlas"
RUNS = "https://github.com/esoteria-hq/atlas/actions/runs"
HEAD = "e1fd521c67068cd2c309936b6be43722071dc695"

Job = tuple[str, str | None, int]
Run = tuple[str, int, str, list[Job]]


def with_jobs(runs: list[Run], workflow: str, conclusions: dict[str, str | None]) -> list[Run]:
    return [
        (
            name,
            run,
            created,
            [(job, conclusions.get(job, conclusion), job_id) for job, conclusion, job_id in jobs]
            if name == workflow
            else jobs,
        )
        for name, run, created, jobs in runs
    ]


WORKFLOW_IDS = {
    "CodeQL": 441131346,
    "evidence": 436983553,
    "ci": 436983540,
    "windows-desktop": 441830269,
    "windows-engine": 440737118,
    "broken": 441900001,
    "mac-desktop": 443290866,
    "cloud-computer": 436983541,
}


def head_commit(
    runs: list[Run], running: frozenset[int], statuses: list[dict[str, Any]]
) -> dict[str, Any]:
    suites: list[dict[str, Any]] = [
        {
            "app": {"slug": "github-actions"},
            "status": "IN_PROGRESS"
            if run in running or any(conclusion is None for _, conclusion, _ in jobs)
            else "COMPLETED",
            "conclusion": None
            if run in running or any(conclusion is None for _, conclusion, _ in jobs)
            else next(
                (bad for bad in ("FAILURE", "CANCELLED") if any(c == bad for _, c, _ in jobs)),
                "SUCCESS",
            ),
            "workflowRun": {
                "databaseId": run,
                "createdAt": created,
                "url": f"{RUNS}/{run}",
                "workflow": {"databaseId": WORKFLOW_IDS[workflow], "name": workflow},
            },
            "checkRuns": {
                "totalCount": len(jobs),
                "nodes": [
                    {
                        "name": job,
                        "status": "COMPLETED" if conclusion else "QUEUED",
                        "conclusion": conclusion,
                        "completedAt": created if conclusion else None,
                        "title": None,
                        "detailsUrl": f"{RUNS}/{run}/job/{job_id}",
                    }
                    for job, conclusion, job_id in jobs
                ],
            },
        }
        for workflow, run, created, jobs in runs
    ]
    suites.append(
        {
            "app": {"slug": "greptile-apps"},
            "status": "QUEUED",
            "workflowRun": None,
            "checkRuns": {"totalCount": 0, "nodes": []},
        }
    )
    return {"oid": HEAD, "checkSuites": {"nodes": suites}, "status": {"contexts": statuses}}


def load_pr_wait() -> ModuleType:
    loader = SourceFileLoader("pr_wait", str(SCRIPT))
    spec = importlib.util.spec_from_loader("pr_wait", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["pr_wait"] = module
    loader.exec_module(module)
    return module


pr_wait = load_pr_wait()


def pull_request(
    runs: list[Run],
    *,
    draft: bool = False,
    running: frozenset[int] = frozenset(),
    statuses: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "url": f"https://github.com/{REPO}/pull/243",
        "state": "OPEN",
        "isDraft": draft,
        "headRefOid": HEAD,
        "baseRefName": "main",
        "mergeStateStatus": "CLEAN",
        "author": {"login": "rowanvholland"},
        "baseRef": {"target": {"oid": "40bd41c71c4bfcbde1da691cfad7fb0a020a75d2"}},
        "comments": {"nodes": []},
        "reviews": {"nodes": []},
        "reviewThreads": {"nodes": []},
        "commits": {"nodes": [{"commit": head_commit(runs, running, statuses or [])}]},
    }


Attempt = tuple[str, str]


def recorded_gh(pr: dict[str, Any], attempts: dict[int, Attempt] | None = None) -> Any:
    """GitHub's answers for one poll. A run's latest attempt is (status, start) from `attempts`,
    or a finished first attempt."""

    def gh(args: list[str], allow: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
        runs = {
            f"repos/{REPO}/actions/runs/{run}": attempt for run, attempt in (attempts or {}).items()
        }
        if args[:2] == ["api", "graphql"]:
            answer = {
                "data": {"viewer": {"login": "rowanvholland"}, "repository": {"pullRequest": pr}}
            }
            out = json.dumps(answer)
        elif args[:2] == ["api", f"repos/{REPO}/rules/branches/main"]:
            out = "check\nevidence\n"
        elif args[0] == "api" and args[1].startswith(f"repos/{REPO}/actions/runs/"):
            status, started = runs.get(args[1], ("completed", ""))
            out = f"{status} {started}\n"
        elif args[0] == "api" and "/compare/" in args[1]:
            out = "0\n"
        else:
            raise pr_wait.GhError("gh: Not Found (HTTP 404)", transient=False)
        return subprocess.CompletedProcess(["gh", *args], 0, out, "")

    return gh


def watch(
    runs: list[Run],
    until: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    draft: bool = False,
    running: frozenset[int] = frozenset(),
    statuses: list[dict[str, Any]] | None = None,
    polls: int = 3,
    attempts: dict[int, Attempt] | None = None,
) -> int | None:
    pr = pull_request(runs, draft=draft, running=running, statuses=statuses)
    return watch_pr(pr, until, monkeypatch, tmp_path, polls=polls, attempts=attempts)


def watch_pr(
    pr: dict[str, Any],
    until: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    polls: int = 3,
    attempts: dict[int, Attempt] | None = None,
) -> int | None:
    return watch_polls([pr] * polls, until, monkeypatch, tmp_path, attempts=attempts)


def watch_polls(
    polls: list[dict[str, Any]],
    until: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    attempts: dict[int, Attempt] | None = None,
) -> int | None:
    """Poll once per recorded state of the PR, in order."""
    monkeypatch.setattr(pr_wait, "STATE_DIR", tmp_path)
    watcher = pr_wait.Watcher(REPO, 243, until, 5)
    try:
        for pr in polls:
            monkeypatch.setattr(pr_wait, "gh", recorded_gh(pr, attempts))
            watcher.poll()
    except SystemExit as stop:
        assert stop.code is None or isinstance(stop.code, int)
        return stop.code
    return None


def finished_at(pr: dict[str, Any], times: dict[str, str]) -> dict[str, Any]:
    for suite in pr["commits"]["nodes"][0]["commit"]["checkSuites"]["nodes"]:
        for job in suite["checkRuns"]["nodes"]:
            job["completedAt"] = times.get(job["name"], job["completedAt"])
    return pr


def concluded(pr: dict[str, Any], run: int, conclusion: str) -> dict[str, Any]:
    for suite in pr["commits"]["nodes"][0]["commit"]["checkSuites"]["nodes"]:
        if suite["workflowRun"] and suite["workflowRun"]["databaseId"] == run:
            suite["conclusion"] = conclusion
    return pr
