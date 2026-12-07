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

Job = tuple[str, str, int]
Run = tuple[str, int, str, list[Job]]

# The head of PR 243, cut to a few jobs per workflow: it was pushed as a draft, so every workflow
# ran once with its jobs skipped, then again when the PR turned ready seven seconds later.
DRAFT_RUNS: list[Run] = [
    ("windows-desktop", 47868903050, "2026-12-07T16:38:11Z", [("tests", "SKIPPED", 146802644077)]),
    (
        "evidence",
        47868903206,
        "2026-12-07T16:38:12Z",
        [("move-uploads", "SKIPPED", 146802644457), ("evidence", "SKIPPED", 146802751024)],
    ),
    (
        "ci",
        47868903763,
        "2026-12-07T16:38:12Z",
        [
            ("changes", "SKIPPED", 146802660777),
            ("python-tests (${{ matrix.name }})", "SKIPPED", 146802666977),
            ("windows-desktop", "SKIPPED", 146802667635),
            ("check", "SKIPPED", 146802684850),
        ],
    ),
]
READY_RUNS: list[Run] = [
    (
        "CodeQL",
        47868886851,
        "2026-12-07T16:38:07Z",
        [("Analyze (python)", "SUCCESS", 146802596385)],
    ),
    (
        "evidence",
        47868924310,
        "2026-12-07T16:38:18Z",
        [("evidence", "SUCCESS", 146802719565), ("move-uploads", "SUCCESS", 146802863025)],
    ),
    ("windows-desktop", 47868924350, "2026-12-07T16:38:18Z", [("tests", "SUCCESS", 146802719165)]),
    (
        "ci",
        47868924446,
        "2026-12-07T16:38:18Z",
        [
            ("changes", "SUCCESS", 146802718845),
            ("python-tests (1/7 selected)", "SUCCESS", 146802944420),
            ("windows-desktop", "SKIPPED", 146802948209),
            ("check", "SUCCESS", 146804841036),
        ],
    ),
]


def with_jobs(runs: list[Run], workflow: str, conclusions: dict[str, str | None]) -> list[Run]:
    """The runs with some jobs of one workflow at another conclusion (None: not finished)."""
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


def head_commit(runs: list[Run]) -> dict[str, Any]:
    """The head commit's check suites as the GraphQL query answers them."""
    suites = [
        {
            "app": {"slug": "github-actions"},
            "workflowRun": {
                "databaseId": run,
                "createdAt": created,
                "workflow": {"name": workflow},
            },
            "checkRuns": {
                "nodes": [
                    {
                        "name": job,
                        "status": "COMPLETED" if conclusion else "QUEUED",
                        "conclusion": conclusion,
                        "title": None,
                        "detailsUrl": f"{RUNS}/{run}/job/{job_id}",
                    }
                    for job, conclusion, job_id in jobs
                ]
            },
        }
        for workflow, run, created, jobs in runs
    ]
    suites.append(
        {"app": {"slug": "greptile-apps"}, "workflowRun": None, "checkRuns": {"nodes": []}}
    )
    return {"oid": HEAD, "checkSuites": {"nodes": suites}, "status": None}


def gh_pr_checks(runs: list[Run]) -> list[dict[str, Any]]:
    """What `gh pr checks --json` prints: one row per job name and workflow, the copy that started
    last. A job still queued has not started, so a draft run's skipped copy stands in for it."""
    rows: dict[tuple[str, str], tuple[tuple[bool, str], dict[str, Any]]] = {}
    buckets = {"SUCCESS": "pass", "SKIPPED": "skipping", "CANCELLED": "cancel", None: "pending"}
    for workflow, run, created, jobs in runs:
        for job, conclusion, job_id in jobs:
            order = (conclusion is not None, created)
            row = {
                "name": job,
                "bucket": buckets.get(conclusion, "fail"),
                "link": f"{RUNS}/{run}/job/{job_id}",
                "description": "",
            }
            if (job, workflow) not in rows or order > rows[job, workflow][0]:
                rows[job, workflow] = (order, row)
    return [row for _, row in rows.values()]


def load_pr_wait() -> ModuleType:
    loader = SourceFileLoader("pr_wait", str(SCRIPT))
    spec = importlib.util.spec_from_loader("pr_wait", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["pr_wait"] = module
    loader.exec_module(module)
    return module


pr_wait = load_pr_wait()


def pull_request(runs: list[Run], *, draft: bool = False) -> dict[str, Any]:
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
        "commits": {"nodes": [{"commit": head_commit(runs)}]},
    }


def recorded_gh(pr: dict[str, Any], runs: list[Run]) -> Any:
    def gh(args: list[str], allow: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["api", "graphql"]:
            answer = {
                "data": {"viewer": {"login": "rowanvholland"}, "repository": {"pullRequest": pr}}
            }
            out = json.dumps(answer)
        elif args[:2] == ["pr", "checks"]:
            out = json.dumps(gh_pr_checks(runs))
        elif args[:2] == ["api", f"repos/{REPO}/rules/branches/main"]:
            out = "check\nevidence\n"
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
    polls: int = 3,
) -> int | None:
    """Poll a few times as the watcher would, and return its exit code (None: still waiting)."""
    monkeypatch.setattr(pr_wait, "STATE_DIR", tmp_path)
    monkeypatch.setattr(pr_wait, "gh", recorded_gh(pull_request(runs, draft=draft), runs))
    watcher = pr_wait.Watcher(REPO, 243, until, 5)
    try:
        for _ in range(polls):
            watcher.poll()
    except SystemExit as stop:
        return stop.code  # type: ignore[return-value]
    return None


def test_required_checks_passed_with_other_checks_still_running_is_not_green(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = DRAFT_RUNS + with_jobs(READY_RUNS, "windows-desktop", {"tests": None})

    assert watch(runs, "green", monkeypatch, tmp_path) is None
    assert capsys.readouterr().out == ""


def test_a_draft_runs_skipped_copies_do_not_stand_in_for_the_ready_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    queued = with_jobs(READY_RUNS, "ci", {"python-tests (1/7 selected)": None, "check": None})
    runs = DRAFT_RUNS + with_jobs(queued, "evidence", {"evidence": None, "move-uploads": None})

    assert watch(runs, "green", monkeypatch, tmp_path) is None
    assert capsys.readouterr().out == ""


def test_a_cancelled_run_needs_a_rerun(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = DRAFT_RUNS + with_jobs(READY_RUNS, "windows-desktop", {"tests": "CANCELLED"})

    assert watch(runs, "green", monkeypatch, tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 check cancelled: tests {RUNS}/47868924350/job/146802719165; "
        f"rerun it: gh run rerun 47868924350 -R {REPO}"
    ]


def test_every_check_finished_and_passed_is_green(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    replaced: Run = (
        "evidence",
        47868920132,
        "2026-12-07T16:38:16Z",
        [("evidence", "CANCELLED", 146802702879), ("move-uploads", "CANCELLED", 146802704483)],
    )
    runs = [*DRAFT_RUNS, replaced, *READY_RUNS]

    assert watch(runs, "green", monkeypatch, tmp_path) == 0
    assert capsys.readouterr().out.startswith("#243 green on e1fd521: ")


@pytest.mark.parametrize("until", ["green", "ready"])
def test_watching_a_draft_says_ci_skips_drafts_and_exits_1(
    until: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert watch(DRAFT_RUNS, until, monkeypatch, tmp_path, draft=True) == 1
    assert capsys.readouterr().out.splitlines() == [
        "#243 draft: CI skips drafts, mark it ready (gh pr ready 243)"
    ]


def test_watching_a_draft_for_any_change_still_reports_events(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pr = pull_request(DRAFT_RUNS, draft=True)
    monkeypatch.setattr(pr_wait, "STATE_DIR", tmp_path)
    monkeypatch.setattr(pr_wait, "gh", recorded_gh(pr, DRAFT_RUNS))
    watcher = pr_wait.Watcher(REPO, 243, "any-change", 5)
    watcher.poll()
    watcher.baseline = False
    url = f"https://github.com/{REPO}/pull/243#issuecomment-1"
    pr["comments"]["nodes"].append(
        {
            "id": "IC_1",
            "url": url,
            "body": "Can this land today?",
            "author": {"login": "a-reviewer", "__typename": "User"},
        }
    )

    with pytest.raises(SystemExit) as stop:
        watcher.poll()

    assert capsys.readouterr().out.splitlines() == [
        f"#243 comment from a-reviewer: Can this land today? {url}"
    ]
    assert stop.value.code == 0
