"""Keep CI fast: a job or a named check over its budget fails, naming its time and its budget."""

import json
import sys
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any, cast

import pytest
import yaml
from ci_budgets import budget_name, check_budget, load, main, over, timed
from own_runners import LABEL, OWN

REPO = Path(__file__).resolve().parents[2]
BUDGETS = load()


def job(name: str, setup: int, running: int, after: int = 3) -> dict[str, Any]:
    """A finished job: `setup` s from its start to its checking step, which ran `running` s."""

    def at(seconds: int) -> str:
        return f"2026-11-22T00:{seconds // 60:02d}:{seconds % 60:02d}Z"

    return {
        "name": name,
        "started_at": at(0),
        "completed_at": at(setup + running + after),
        "steps": [
            {"name": "Run actions/checkout@x", "started_at": at(0), "completed_at": at(setup)},
            {
                "name": "Run scripts/check desktop-tests --shard=2/4",
                "started_at": at(setup),
                "completed_at": at(setup + running),
            },
        ],
    }


def test_jobs_within_their_budgets_pass() -> None:
    lines, problems = over([job("desktop (2/4)", 8, 24)], BUDGETS)

    assert problems == []
    assert lines == ["desktop (2/4): setup 8/25 s, running 24/45 s, total 35/70 s"]


def test_a_slow_job_is_named_with_its_time_and_its_budget() -> None:
    _, problems = over([job("desktop (2/4)", 8, 60)], BUDGETS)

    assert problems == [
        "desktop (2/4): running took 60 s, over its budget of 45 s",
        "desktop (2/4): total took 71 s, over its budget of 70 s",
    ]


@pytest.mark.parametrize(("running", "exit_code"), [(24, 0), (60, 1)])
def test_job_budget_gate_checks_only_jobs_on_our_runner(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    running: int,
    exit_code: int,
) -> None:
    jobs = [
        {**job("changes", 9, 20), "labels": ["ubuntu-24.04"]},
        {**job("desktop (2/4)", 8, running), "labels": ["self-hosted", LABEL]},
    ]
    monkeypatch.setenv("GITHUB_REPOSITORY", "esoteria-hq/atlas")
    monkeypatch.setenv("GITHUB_RUN_ID", "47117800006")

    def fake_gh(args: list[str], **_kwargs: object) -> CompletedProcess[str]:
        return CompletedProcess(args, 0, stdout=json.dumps({"jobs": jobs}))

    monkeypatch.setattr("ci_budgets.subprocess.run", fake_gh)

    assert main(["jobs"]) == exit_code
    said = capsys.readouterr().out
    assert "changes:" not in said
    assert f"desktop (2/4): setup 8/25 s, running {running}/45 s" in said


def test_a_slow_setup_is_named_too() -> None:
    _, problems = over([job("python-static", 30, 30)], BUDGETS)

    assert problems == ["python-static: setup took 30 s, over its budget of 25 s"]


def test_a_shard_on_our_own_machine_answers_to_its_own_budget() -> None:
    # Its setup and its cores differ from Blacksmith's, so one budget would hide either's change.
    own = {
        **BUDGETS,
        "jobs": BUDGETS["jobs"]
        | {"python-tests (own shard)": {"setup": 10, "running": 230, "total": 300}},
    }
    _, problems = over(
        [job("python-tests (3/8 own)", 20, 100), job("python-tests (3/8)", 20, 100)], own
    )

    assert problems == ["python-tests (3/8 own): setup took 20 s, over its budget of 10 s"]


def test_a_job_with_no_budget_fails_so_a_new_job_gets_one() -> None:
    _, problems = over([job("lighthouse", 5, 5)], BUDGETS)

    assert problems == ["lighthouse: no budget in .github/ci-budgets.json; add one"]


def test_the_check_job_and_a_job_that_checked_nothing_are_not_held() -> None:
    skipped: dict[str, Any] = {"name": "formal", "started_at": None, "completed_at": None}

    assert over([job("check", 50, 50), skipped], BUDGETS) == ([], [])


def test_every_job_ci_yml_runs_has_a_budget() -> None:
    workflow = yaml.safe_load((REPO / ".github/workflows/ci.yml").read_text())
    jobs = cast(dict[str, dict[str, Any]], workflow["jobs"])
    names: set[str] = set()
    for key, spec in jobs.items():
        matrix: dict[str, Any] = spec.get("strategy", {}).get("matrix", {})
        include = cast(list[dict[str, str]] | str, matrix.get("include", []))
        named = str(spec.get("name", key))
        if isinstance(include, list) and include:
            names |= {named.replace("${{ matrix.name }}", entry["name"]) for entry in include}
        elif matrix:
            # Planned by `changes`: a shard's name is its place among them, `(3/8)`, and says
            # when it runs on our own machine.
            names |= {named.replace("${{ matrix.name }}", f"3/8{own}") for own in ("", OWN)}
        else:
            names.add(key)
    budgeted = set(BUDGETS["jobs"]) | set(BUDGETS["unbudgeted"])

    assert {budget_name(name) for name in names} <= budgeted


def test_the_brief_s_ceilings_are_budgets_or_named_targets() -> None:
    # Setup under 15 s, lint and format under 1 s, typecheck under 5 s, a test shard under 30 s:
    # each budget above one names it as its target, so the gap stays in the reviewed file.
    for name, budget in BUDGETS["jobs"].items():
        target = budget.get("target", {})
        assert budget["setup"] <= 15 or target.get("setup") == 15, name
    shard = BUDGETS["jobs"]["desktop (shard)"]
    assert shard["running"] <= 30 or shard["target"]["running"] == 30
    for name, ceiling in {"format": 1, "lint": 1, "types": 5}.items():
        for side in ("python", "desktop"):
            found = BUDGETS["checks"][f"{side} {name}"]
            assert found <= ceiling if isinstance(found, int) else found["target"] == ceiling


def _format_budget() -> float:
    budget = check_budget("python format", BUDGETS)
    assert budget is not None
    return budget


def _costing(seconds: float) -> list[str]:
    """A command that spends `seconds` of CPU, a little past them."""
    spin = (
        "import time\nstart = time.process_time()\n"
        f"while time.process_time() - start < {seconds}: pass"
    )
    return [sys.executable, "-c", spin]


def test_a_check_over_its_budget_fails_on_ci_though_it_passed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CI", "true")
    budget = _format_budget()

    assert timed("python format", _costing(budget + 0.3), BUDGETS) == 1
    said = capsys.readouterr().out
    assert "ci budgets: python format took " in said
    assert f"s of CPU, over its budget of {budget} s" in said


def test_a_check_that_waits_past_its_budget_costs_no_more_and_passes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Merge-queue run 44975277827: on a slow runner every desktop check took about twice its
    # usual time, and lint failed its budget without costing more. Waiting isn't cost.
    monkeypatch.setenv("CI", "true")
    budget = _format_budget()
    waits = [sys.executable, "-c", f"import time; time.sleep({budget + 0.3})"]

    assert timed("python format", waits, BUDGETS) == 0
    assert "over its budget" not in capsys.readouterr().out


def test_off_ci_a_slow_check_only_says_its_time(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("CI", raising=False)
    budget = _format_budget()

    assert timed("python format", _costing(budget + 0.3), BUDGETS) == 0
    assert f"s of CPU of its {budget} s budget, in " in capsys.readouterr().out


def test_a_check_with_no_budget_keeps_its_own_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CI", "true")

    assert timed("docs", [sys.executable, "-c", "raise SystemExit(3)"], BUDGETS) == 3
