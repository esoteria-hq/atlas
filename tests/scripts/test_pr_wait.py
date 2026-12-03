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
REPO = "esoteria-hq/atlas-agent"
RUNS = "https://github.com/esoteria-hq/atlas-agent/actions/runs"

# `gh pr checks 156 --json name,bucket,link,description` on a draft: every job skipped.
DRAFT_CHECKS = [
    {
        "bucket": "skipping",
        "description": "",
        "link": f"{RUNS}/40243383404/job/121319791637",
        "name": "desktop (${{ matrix.shard }}/2)",
    },
    {
        "bucket": "skipping",
        "description": "",
        "link": f"{RUNS}/40243383404/job/121319766360",
        "name": "python-static",
    },
    {
        "bucket": "skipping",
        "description": "",
        "link": f"{RUNS}/40243383404/job/121319766144",
        "name": "python-tests (${{ matrix.shard }}/3)",
    },
]
# `gh pr checks 284 ...` on a ready PR once CI finished, cut to three jobs.
READY_CHECKS = [
    {
        "bucket": "pass",
        "description": "",
        "link": f"{RUNS}/42850230818/job/129951432107",
        "name": "check",
    },
    {
        "bucket": "pass",
        "description": "",
        "link": f"{RUNS}/42850230941/job/129948559405",
        "name": "evidence",
    },
    {
        "bucket": "pass",
        "description": "",
        "link": f"{RUNS}/42850230818/job/129948558921",
        "name": "python-static",
    },
]


def load_pr_wait() -> ModuleType:
    loader = SourceFileLoader("pr_wait", str(SCRIPT))
    spec = importlib.util.spec_from_loader("pr_wait", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["pr_wait"] = module
    loader.exec_module(module)
    return module


pr_wait = load_pr_wait()


def pull_request(*, draft: bool) -> dict[str, Any]:
    """The PR node of pr-wait's GraphQL answer, as GitHub gave it for PR 156."""
    return {
        "url": f"https://github.com/{REPO}/pull/156",
        "state": "OPEN",
        "isDraft": draft,
        "headRefOid": "9a62c5ed07ad5b143b79512657fca48f8349d5c7",
        "baseRefName": "main",
        "mergeStateStatus": "UNKNOWN",
        "author": {"login": "rowanvholland"},
        "baseRef": {"target": {"oid": "40bd41c71c4bfcbde1da691cfad7fb0a020a75d2"}},
        "comments": {"nodes": []},
        "reviews": {"nodes": []},
        "reviewThreads": {"nodes": []},
    }


def verdict(pr: dict[str, Any], rows: list[dict[str, Any]], required: set[str]) -> Any:
    return pr_wait.ci_verdict(pr, pr_wait.collapse_checks(rows), required)


def test_a_draft_with_every_check_skipped_is_not_green() -> None:
    assert not verdict(pull_request(draft=True), DRAFT_CHECKS, set()).green


def test_a_ready_pr_with_every_required_check_passed_is_green() -> None:
    assert verdict(pull_request(draft=False), READY_CHECKS, {"check", "evidence"}).green


def test_a_skipped_required_check_on_a_ready_pr_is_not_a_failure() -> None:
    rows = [
        {**row, "bucket": "skipping"} if row["name"] == "evidence" else row for row in READY_CHECKS
    ]

    result = verdict(pull_request(draft=False), rows, {"check", "evidence"})

    assert result.failed == ()
    assert result.green


def recorded_gh(pr: dict[str, Any], rows: list[dict[str, Any]]) -> Any:
    """Answers gh as GitHub did; no required checks, as on this private repo's plan."""

    def gh(args: list[str], allow: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["api", "graphql"]:
            answer = {
                "data": {"viewer": {"login": "rowanvholland"}, "repository": {"pullRequest": pr}}
            }
            out = json.dumps(answer)
        elif args[:2] == ["pr", "checks"]:
            out = json.dumps(rows)
        elif args[0] == "api" and "/compare/" in args[1]:
            out = "0\n"
        else:
            raise pr_wait.GhError("gh: Not Found (HTTP 404)", transient=False)
        return subprocess.CompletedProcess(["gh", *args], 0, out, "")

    return gh


@pytest.mark.parametrize("until", ["green", "ready"])
def test_watching_a_draft_says_ci_skips_drafts_and_exits_1(
    until: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(pr_wait, "STATE_DIR", tmp_path)
    monkeypatch.setattr(pr_wait, "gh", recorded_gh(pull_request(draft=True), DRAFT_CHECKS))
    watcher = pr_wait.Watcher(REPO, 156, until, 5)

    with pytest.raises(SystemExit) as stop:
        for _ in range(3):
            watcher.poll()

    assert capsys.readouterr().out.splitlines() == [
        "#156 draft: CI skips drafts, mark it ready (gh pr ready 156)"
    ]
    assert stop.value.code == 1


def test_watching_a_draft_for_any_change_still_reports_events(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pr = pull_request(draft=True)
    monkeypatch.setattr(pr_wait, "STATE_DIR", tmp_path)
    monkeypatch.setattr(pr_wait, "gh", recorded_gh(pr, DRAFT_CHECKS))
    watcher = pr_wait.Watcher(REPO, 156, "any-change", 5)
    watcher.poll()
    watcher.baseline = False
    url = f"https://github.com/{REPO}/pull/156#issuecomment-1"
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
        f"#156 comment from a-reviewer: Can this land today? {url}"
    ]
    assert stop.value.code == 0
