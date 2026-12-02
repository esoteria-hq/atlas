"""What every eval's runner shares: the token trials the command line switches on for each case's
profile, and a report named for the model and those trials, so runs with and without compare."""

import json
import sys
from pathlib import Path

import pytest

from evals.runner import trial_switches, write_report


def test_no_trial_is_switched_on_unless_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["run.py", "--model", "gpt-6-luna"])

    assert trial_switches() == ""


def test_each_named_trial_is_switched_on_in_the_profiles_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run.py",
            "--token-trial",
            "task_note_definitions_in_prompt",
            "--token-trial",
            "browser_history_compaction",
        ],
    )

    assert trial_switches() == (
        "token_trials:\n  browser_history_compaction: on\n  task_note_definitions_in_prompt: on\n"
    )


def test_a_trial_the_profile_would_ignore_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["run.py", "--token-trial", "task_note_terms"])

    with pytest.raises(SystemExit):
        trial_switches()


def test_a_report_under_trials_is_named_for_them_beside_the_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_report(tmp_path, "gpt-6-luna", [{"passed": True}])
    monkeypatch.setattr(sys, "argv", ["run.py", "--token-trial", "browser_history_compaction"])

    write_report(tmp_path, "gpt-6-luna", [{"passed": False}])

    default, trial = sorted((tmp_path / "results").iterdir(), key=lambda path: len(path.name))
    assert default.name.endswith("-gpt-6-luna.json")
    assert trial.name.endswith("-gpt-6-luna+browser_history_compaction.json")
    assert json.loads(trial.read_text())["token_trials"] == ["browser_history_compaction"]
