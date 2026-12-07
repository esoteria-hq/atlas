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

# PR 243's head, cut down: each workflow ran once as a draft (jobs skipped), then again once ready.
READY_AT = "2026-12-07T16:38:13Z"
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
        "timelineItems": {"nodes": [{"createdAt": READY_AT}]},
        "comments": {"nodes": []},
        "reviews": {"nodes": []},
        "reviewThreads": {"nodes": []},
        "commits": {"nodes": [{"commit": head_commit(runs, running, statuses or [])}]},
    }


def recorded_gh(pr: dict[str, Any]) -> Any:
    def gh(args: list[str], allow: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["api", "graphql"]:
            answer = {
                "data": {"viewer": {"login": "rowanvholland"}, "repository": {"pullRequest": pr}}
            }
            out = json.dumps(answer)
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
    running: frozenset[int] = frozenset(),
    statuses: list[dict[str, Any]] | None = None,
    polls: int = 3,
) -> int | None:
    pr = pull_request(runs, draft=draft, running=running, statuses=statuses)
    return watch_pr(pr, until, monkeypatch, tmp_path, polls=polls)


def watch_pr(
    pr: dict[str, Any],
    until: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    polls: int = 3,
) -> int | None:
    monkeypatch.setattr(pr_wait, "STATE_DIR", tmp_path)
    monkeypatch.setattr(pr_wait, "gh", recorded_gh(pr))
    watcher = pr_wait.Watcher(REPO, 243, until, 5)
    try:
        for _ in range(polls):
            watcher.poll()
    except SystemExit as stop:
        assert stop.code is None or isinstance(stop.code, int)
        return stop.code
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


# PR 249's evidence runs: a description edit started a second run, which cancelled the first. The
# second run creates its move-uploads job only once its evidence job passes, 12 s after the cancel.
REPLACED_EVIDENCE: Run = (
    "evidence",
    47876829936,
    "2026-12-07T17:16:55Z",
    [("evidence", "CANCELLED", 146830651883), ("move-uploads", "CANCELLED", 146830835112)],
)
REPLACING_EVIDENCE: Run = (
    "evidence",
    47876852578,
    "2026-12-07T17:17:02Z",
    [("evidence", "SUCCESS", 146830839917)],
)
WITHOUT_READY_EVIDENCE = [run for run in READY_RUNS if run[0] != "evidence"]


def test_a_run_cancelled_by_a_newer_run_still_in_flight_is_not_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = [*DRAFT_RUNS, *WITHOUT_READY_EVIDENCE, REPLACED_EVIDENCE, REPLACING_EVIDENCE]

    assert watch(runs, "green", monkeypatch, tmp_path, running=frozenset({47876852578})) is None
    assert capsys.readouterr().out == ""


def test_a_newer_run_that_finished_replaces_the_cancelled_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    replacing: Run = (
        "evidence",
        47876852578,
        "2026-12-07T17:17:02Z",
        [("evidence", "SUCCESS", 146830839917), ("move-uploads", "SUCCESS", 146830975070)],
    )
    runs = [*DRAFT_RUNS, *WITHOUT_READY_EVIDENCE, REPLACED_EVIDENCE, replacing]

    assert watch(runs, "green", monkeypatch, tmp_path) == 0
    assert capsys.readouterr().out.startswith("#243 green on e1fd521: ")


def test_a_pr_just_marked_ready_waits_for_its_ready_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert watch(DRAFT_RUNS, "green", monkeypatch, tmp_path) is None
    assert capsys.readouterr().out == ""


def test_a_required_check_skipped_in_a_run_still_going_waits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # PR 247: a run an edit started while it was a draft was still going when it was marked ready.
    runs = DRAFT_RUNS + WITHOUT_READY_EVIDENCE

    assert watch(runs, "green", monkeypatch, tmp_path, running=frozenset({47868903206})) is None
    assert capsys.readouterr().out == ""


def test_a_ready_run_whose_jobs_all_skip_is_green(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = DRAFT_RUNS + with_jobs(READY_RUNS, "windows-desktop", {"tests": "SKIPPED"})

    assert watch(runs, "green", monkeypatch, tmp_path) == 0
    assert capsys.readouterr().out.startswith("#243 green on e1fd521: ")


def test_a_required_check_skipped_in_a_run_that_ran_exits_1(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = DRAFT_RUNS + with_jobs(READY_RUNS, "ci", {"check": "SKIPPED"})

    assert watch(runs, "green", monkeypatch, tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 required check skipped: check {RUNS}/47868924446/job/146804841036; "
        "green needs it to pass"
    ]


def test_a_required_check_that_ends_neutral_exits_1(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = DRAFT_RUNS + with_jobs(READY_RUNS, "evidence", {"evidence": "NEUTRAL"})

    assert watch(runs, "green", monkeypatch, tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 required check neutral: evidence {RUNS}/47868924310/job/146802719565; "
        "green needs it to pass"
    ]


def test_a_status_context_counts_like_a_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    preview = {
        "context": "preview",
        "state": "PENDING",
        "description": "Building",
        "targetUrl": "https://preview.example/243",
    }
    runs = DRAFT_RUNS + READY_RUNS

    assert watch(runs, "green", monkeypatch, tmp_path, statuses=[preview]) is None
    assert capsys.readouterr().out == ""
    failed = {**preview, "state": "FAILURE"}
    (tmp_path / "failed").mkdir()
    assert watch(runs, "green", monkeypatch, tmp_path / "failed", statuses=[failed]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "#243 check failed: preview https://preview.example/243"
    ]


def test_a_run_with_more_jobs_than_one_read_returns_stops_the_watcher(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pr = pull_request(DRAFT_RUNS + READY_RUNS)
    suites: list[dict[str, Any]] = pr["commits"]["nodes"][0]["commit"]["checkSuites"]["nodes"]
    ci = next(
        suite
        for suite in suites
        if suite["workflowRun"] and suite["workflowRun"]["databaseId"] == 47868924446
    )
    ci["checkRuns"]["totalCount"] = 101

    assert watch_pr(pr, "green", monkeypatch, tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 pr-wait stopped: run {RUNS}/47868924446 has 101 jobs and pr-wait reads 100 at most"
    ]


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
    monkeypatch.setattr(pr_wait, "gh", recorded_gh(pr))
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
