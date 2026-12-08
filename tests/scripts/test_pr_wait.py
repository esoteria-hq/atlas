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

# PR 243's head, cut down: each workflow ran once as a draft (jobs skipped), then again once it was
# marked ready at 16:38:13.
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
        "timelineItems": {"nodes": [{"createdAt": "2026-12-07T16:38:13Z"}]},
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


# PR 249's head 2bd24a7 during GitHub's Actions outage: marked ready at 19:42:16, it got its draft
# runs (every job skipped) two minutes later, and its ready runs at 19:49:43.
OUTAGE_READY_AT = "2026-12-07T19:42:16Z"
OUTAGE_DRAFT_RUNS: list[Run] = [
    (
        "evidence",
        47901002518,
        "2026-12-07T19:31:55Z",
        [("move-uploads", "SKIPPED", 146919792194), ("evidence", "SKIPPED", 146919925475)],
    ),
    (
        "evidence",
        47902723270,
        "2026-12-07T19:44:26Z",
        [("evidence", "SKIPPED", 146919688077), ("move-uploads", "SKIPPED", 146919688831)],
    ),
    (
        "ci",
        47902758950,
        "2026-12-07T19:44:33Z",
        [
            ("python-static", "SKIPPED", 146919798093),
            ("check", "SKIPPED", 146919799052),
            ("python-tests (${{ matrix.name }})", "SKIPPED", 146919799335),
            ("changes", "SKIPPED", 146919930648),
        ],
    ),
    (
        "windows-engine",
        47902758877,
        "2026-12-07T19:44:33Z",
        [("engine", "SKIPPED", 146919794192), ("installer", "SKIPPED", 146919795481)],
    ),
]
OUTAGE_READY_RUNS: list[Run] = [
    (
        "evidence",
        47903929275,
        "2026-12-07T19:49:43Z",
        [("evidence", "SUCCESS", 146923675143), ("move-uploads", "SUCCESS", 146923822497)],
    ),
    (
        "ci",
        47903929770,
        "2026-12-07T19:49:43Z",
        [
            ("changes", "SUCCESS", 146923679451),
            ("python-tests (1/1 selected)", "SUCCESS", 146923890090),
            ("python-static", "SUCCESS", 146923890192),
            ("check", "SUCCESS", 146925818257),
        ],
    ),
    (
        "windows-engine",
        47903929514,
        "2026-12-07T19:49:43Z",
        [
            ("engine (windows-latest)", "SUCCESS", 146923676701),
            ("installer", "SUCCESS", 146923677234),
        ],
    ),
]


def test_draft_runs_created_after_the_pr_was_marked_ready_wait_for_the_ready_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def at(runs: list[Run]) -> dict[str, Any]:
        pr = pull_request(runs)
        pr["timelineItems"] = {"nodes": [{"createdAt": OUTAGE_READY_AT}]}
        return pr

    before = at(OUTAGE_DRAFT_RUNS)
    after = at(OUTAGE_DRAFT_RUNS + OUTAGE_READY_RUNS)

    assert watch_polls([before] * 3, "green", monkeypatch, tmp_path) is None
    assert capsys.readouterr().out == ""
    assert watch_polls([before] * 3 + [after] * 2, "green", monkeypatch, tmp_path) == 0
    assert capsys.readouterr().out.startswith("#243 green on e1fd521: ")


def test_a_required_check_skipped_in_a_run_still_going_waits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # PR 247: a run an edit started while it was a draft was still going when it was marked ready.
    runs = DRAFT_RUNS + WITHOUT_READY_EVIDENCE

    assert watch(runs, "green", monkeypatch, tmp_path, running=frozenset({47868903206})) is None
    assert capsys.readouterr().out == ""


# PR 256's head bc2edbe at 20:34, marked ready at 20:00:31. Its draft runs registered at 20:00:36,
# one second after its ready runs, and cancelled the ready windows-desktop and mac-desktop runs.
# Nobody reran those. The draft ci run's `check` was cancelled too; its rerun at 20:33 skipped it.
LATE_DRAFT_RUNS: list[Run] = [
    (
        "windows-desktop",
        47906297127,
        "2026-12-07T20:00:35Z",
        [("tests", "CANCELLED", 146931608070)],
    ),
    (
        "evidence",
        47906297273,
        "2026-12-07T20:00:35Z",
        [("evidence", "SUCCESS", 146934644601), ("move-uploads", "SUCCESS", 146934769811)],
    ),
    (
        "ci",
        47906297455,
        "2026-12-07T20:00:35Z",
        [
            ("changes", "SUCCESS", 146931692877),
            ("python-static", "SUCCESS", 146931948869),
            ("python-tests (1/2 selected)", "SUCCESS", 146931949352),
            ("mac-desktop", "SKIPPED", 146931951697),
            ("check", "SUCCESS", 146934278824),
        ],
    ),
    ("mac-desktop", 47906297474, "2026-12-07T20:00:35Z", [("tests", "CANCELLED", 146931609001)]),
    ("mac-desktop", 47906298612, "2026-12-07T20:00:36Z", [("tests", "SKIPPED", 146931625025)]),
    (
        "evidence",
        47906298826,
        "2026-12-07T20:00:36Z",
        [("move-uploads", "SKIPPED", 146931632678), ("evidence", "SKIPPED", 146931692945)],
    ),
    (
        "ci",
        47906298836,
        "2026-12-07T20:00:36Z",
        [
            ("changes", "SKIPPED", 146954434399),
            ("python-static", "SKIPPED", 146954365287),
            ("check", "SKIPPED", 146954366670),
        ],
    ),
    ("windows-desktop", 47906299111, "2026-12-07T20:00:36Z", [("tests", "SKIPPED", 146931719840)]),
]


def test_a_draft_run_registered_after_the_ready_run_does_not_hide_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pr = pull_request(LATE_DRAFT_RUNS)
    pr["timelineItems"] = {"nodes": [{"createdAt": "2026-12-07T20:00:31Z"}]}

    assert watch_pr(pr, "green", monkeypatch, tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 check cancelled: tests {RUNS}/47906297127/job/146931608070; "
        f"rerun it: gh run rerun 47906297127 -R {REPO}"
    ]


# PR 251's head 5c8eacc14, marked ready at 19:54:33. Its ready runs registered at 19:54:54 and its
# draft runs at 19:55:34, which cancelled them; the ready runs were rerun from 19:57. At 20:05 the
# reruns of windows-engine, mac-desktop and cloud-computer were still going; the last finished at
# 20:14:04. A windows-desktop run from 19:25 failed at startup, before any job.
def late_draft_reruns(going: bool) -> list[Run]:
    running = None if going else "SUCCESS"
    return [
        ("windows-desktop", 47900439155, "2026-12-07T19:25:02Z", []),
        (
            "windows-engine",
            47905124977,
            "2026-12-07T19:54:54Z",
            [
                ("installer", "SUCCESS", 146929219230),
                ("engine (windows-latest)", running, 146929219812),
            ],
        ),
        (
            "windows-desktop",
            47905125085,
            "2026-12-07T19:54:54Z",
            [("tests", "SUCCESS", 146929199212)],
        ),
        (
            "evidence",
            47905125098,
            "2026-12-07T19:54:54Z",
            [("evidence", "SUCCESS", 146927565047), ("move-uploads", "SUCCESS", 146927684269)],
        ),
        ("mac-desktop", 47905125148, "2026-12-07T19:54:54Z", [("tests", running, 146929180015)]),
        (
            "ci",
            47905125186,
            "2026-12-07T19:54:54Z",
            [
                ("changes", "SUCCESS", 146929799326),
                ("python-static", "SUCCESS", 146929962472),
                ("check", "SUCCESS", 146932978874),
            ],
        ),
        (
            "cloud-computer",
            47905125245,
            "2026-12-07T19:54:54Z",
            [
                ("where", "SUCCESS", 146929169210),
                ("conformance", running, 146929169327),
                ("service (1/3)", "SUCCESS", 146929260827),
            ],
        ),
        ("mac-desktop", 47905282803, "2026-12-07T19:55:34Z", [("tests", "SKIPPED", 146928310145)]),
        (
            "evidence",
            47905282940,
            "2026-12-07T19:55:34Z",
            [("evidence", "SKIPPED", 146928080896), ("move-uploads", "SKIPPED", 146928190714)],
        ),
        (
            "cloud-computer",
            47905283129,
            "2026-12-07T19:55:34Z",
            [("where", "SKIPPED", 146928286868), ("conformance", "SKIPPED", 146928360822)],
        ),
        (
            "windows-desktop",
            47905283169,
            "2026-12-07T19:55:34Z",
            [("tests", "SKIPPED", 146928255732)],
        ),
        (
            "ci",
            47905283225,
            "2026-12-07T19:55:34Z",
            [("changes", "SKIPPED", 146928441433), ("check", "SKIPPED", 146928443896)],
        ),
        (
            "windows-engine",
            47905283305,
            "2026-12-07T19:55:34Z",
            [("engine", "SKIPPED", 146928171570), ("installer", "SKIPPED", 146928244587)],
        ),
    ]


def concluded(pr: dict[str, Any], run: int, conclusion: str) -> dict[str, Any]:
    for suite in pr["commits"]["nodes"][0]["commit"]["checkSuites"]["nodes"]:
        if suite["workflowRun"] and suite["workflowRun"]["databaseId"] == run:
            suite["conclusion"] = conclusion
    return pr


def test_a_draft_run_registered_after_the_ready_run_waits_for_its_rerun(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def at(going: bool) -> dict[str, Any]:
        pr = concluded(pull_request(late_draft_reruns(going)), 47900439155, "STARTUP_FAILURE")
        pr["timelineItems"] = {"nodes": [{"createdAt": "2026-12-07T19:54:33Z"}]}
        return pr

    assert watch_polls([at(going=True)] * 3, "green", monkeypatch, tmp_path) is None
    assert capsys.readouterr().out == ""
    (tmp_path / "later").mkdir()
    later = [at(going=True)] * 3 + [at(going=False)] * 2
    assert watch_polls(later, "green", monkeypatch, tmp_path / "later") == 0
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


# PR 230's head at 14:25:00. `python-tests (7/8)` failed, and `gh run rerun --failed` started the
# ci run's second attempt at 14:24:42. Until that attempt creates its own `check` (14:32:00), the
# latest `check` is the first attempt's failure.
RERUN_ATTEMPT = {47837615324: ("in_progress", "2026-12-07T14:24:42Z")}
RERUN_RUNS: list[Run] = [
    (
        "evidence",
        47837615102,
        "2026-12-07T14:04:46Z",
        [("evidence", "SUCCESS", 146692583212), ("move-uploads", "SUCCESS", 146692682452)],
    ),
    (
        "windows-engine",
        47837615221,
        "2026-12-07T14:04:46Z",
        [
            ("installer", "SUCCESS", 146692583972),
            ("engine (windows-latest)", "SUCCESS", 146692585137),
        ],
    ),
    (
        "ci",
        47837615324,
        "2026-12-07T14:04:46Z",
        [
            ("changes", "SUCCESS", 146706271949),
            ("python-static", "SUCCESS", 146706272985),
            ("python-tests (7/8)", None, 146706276760),
            ("check", "FAILURE", 146700324365),
        ],
    ),
]


def finished_at(pr: dict[str, Any], times: dict[str, str]) -> dict[str, Any]:
    for suite in pr["commits"]["nodes"][0]["commit"]["checkSuites"]["nodes"]:
        for job in suite["checkRuns"]["nodes"]:
            job["completedAt"] = times.get(job["name"], job["completedAt"])
    return pr


def test_a_rerun_still_going_is_not_read_as_the_old_attempts_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pr = finished_at(pull_request(RERUN_RUNS), {"check": "2026-12-07T14:16:22Z"})

    assert watch_pr(pr, "green", monkeypatch, tmp_path, attempts=RERUN_ATTEMPT) is None
    assert capsys.readouterr().out == ""


def test_a_rerun_just_requested_is_not_read_as_the_old_attempts_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Right after `gh run rerun --failed`, the run's check suite can still read finished.
    runs = with_jobs(RERUN_RUNS, "ci", {"python-tests (7/8)": "FAILURE"})
    requested = {47837615324: ("queued", "2026-12-07T14:24:42Z")}

    assert watch(runs, "green", monkeypatch, tmp_path, attempts=requested) is None
    assert capsys.readouterr().out == ""


def test_a_job_failing_in_the_rerun_is_reported_at_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = with_jobs(RERUN_RUNS, "ci", {"python-tests (7/8)": "FAILURE"})
    pr = finished_at(
        pull_request(runs, running=frozenset({47837615324})),
        {"check": "2026-12-07T14:16:22Z", "python-tests (7/8)": "2026-12-07T14:31:59Z"},
    )

    assert watch_pr(pr, "green", monkeypatch, tmp_path, polls=1, attempts=RERUN_ATTEMPT) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 check failed: python-tests (7/8) {RUNS}/47837615324/job/146706276760"
    ]


def test_a_rerun_of_a_cancelled_run_still_going_is_not_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = DRAFT_RUNS + with_jobs(READY_RUNS, "windows-desktop", {"tests": "CANCELLED"})
    rerun = {47868924350: ("in_progress", "2026-12-07T17:02:10Z")}
    running = frozenset({47868924350})

    assert watch(runs, "green", monkeypatch, tmp_path, running=running, attempts=rerun) is None
    assert capsys.readouterr().out == ""


def test_a_cancel_is_reported_while_other_checks_still_change(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cancelled = DRAFT_RUNS + with_jobs(READY_RUNS, "windows-desktop", {"tests": "CANCELLED"})
    queued: dict[str, str | None] = {"python-tests (1/7 selected)": None, "check": None}
    running = pull_request(with_jobs(cancelled, "ci", queued))
    progressed = pull_request(with_jobs(cancelled, "ci", {"check": None}))

    assert watch_polls([running, progressed], "green", monkeypatch, tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 check cancelled: tests {RUNS}/47868924350/job/146802719165; "
        f"rerun it: gh run rerun 47868924350 -R {REPO}"
    ]


def test_a_failed_lookup_of_the_required_checks_is_tried_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pr = pull_request(DRAFT_RUNS + with_jobs(READY_RUNS, "ci", {"check": "SKIPPED"}))
    answer = recorded_gh(pr)
    lookups: list[str] = []

    def gh(args: list[str], allow: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
        if args[1] == f"repos/{REPO}/rules/branches/main":
            lookups.append(args[1])
            if len(lookups) == 1:
                raise pr_wait.GhError("gh: HTTP 502: Bad Gateway", transient=True)
        return answer(args, allow)

    monkeypatch.setattr(pr_wait, "STATE_DIR", tmp_path)
    monkeypatch.setattr(pr_wait, "gh", gh)

    def no_wait(seconds: float) -> None:
        return None

    monkeypatch.setattr(pr_wait.time, "sleep", no_wait)

    with pytest.raises(SystemExit) as stop:
        pr_wait.Watcher(REPO, 243, "green", 5).run()

    assert stop.value.code == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 required check skipped: check {RUNS}/47868924446/job/146804841036; "
        "green needs it to pass"
    ]


@pytest.mark.parametrize(
    ("created", "conclusion"),
    [
        ("2026-12-07T16:38:18Z", "FAILURE"),
        ("2026-12-07T16:38:18Z", "TIMED_OUT"),
        # PR 251's CodeQL run failed at startup before the PR was last marked ready.
        ("2026-12-07T16:38:07Z", "STARTUP_FAILURE"),
    ],
)
def test_a_finished_run_with_no_jobs_that_failed_exits_1(
    created: str,
    conclusion: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    broken: Run = ("broken", 47868924999, created, [])
    pr = concluded(pull_request(DRAFT_RUNS + READY_RUNS + [broken]), 47868924999, conclusion)

    assert watch_pr(pr, "green", monkeypatch, tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 check failed: broken run {RUNS}/47868924999"
    ]


def test_a_finished_run_with_no_jobs_that_was_cancelled_needs_a_rerun(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken: Run = ("broken", 47868924999, "2026-12-07T16:38:18Z", [])
    pr = concluded(pull_request(DRAFT_RUNS + READY_RUNS + [broken]), 47868924999, "CANCELLED")

    assert watch_pr(pr, "green", monkeypatch, tmp_path) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"#243 check cancelled: broken run {RUNS}/47868924999; "
        f"rerun it: gh run rerun 47868924999 -R {REPO}"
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
