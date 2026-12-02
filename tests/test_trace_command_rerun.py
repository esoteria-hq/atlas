"""`atlas rerun`, which sends a recorded call, a whole run or a set of runs again: refused without
the configured model's key, what it sent and both answers, where a run parted from the first; and an
Admin's command reading the server's keys unless already set."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from atlas.harness.model_apis import MODEL_APIS
from tests.trace_command_cases import dana as dana


def test_rerun_refuses_without_the_configured_models_key(
    isolated_home: Path, shipped_models: Path
) -> None:
    # The command runs in its own process, so on the shipped models.yaml's model.
    shipped = yaml.safe_load(shipped_models.read_text())["llm"]
    api = MODEL_APIS[shipped["apis"][shipped["model"]]]
    keys = {api.key_name for api in MODEL_APIS.values()}
    done = subprocess.run(
        [sys.executable, "-c", "from atlas.cli import main; main()", "rerun", "r1", "--call", "1"],
        capture_output=True,
        text=True,
        env={key: value for key, value in os.environ.items() if key not in keys}
        | {"ATLAS_HOME": str(isolated_home)},
    )
    assert (done.returncode, done.stderr) == (
        1,
        f"atlas rerun: no {api.name} key ({api.key_name}) to send it with\n",
    )


def test_rerun_says_what_it_sent_and_both_answers() -> None:
    from atlas import rerun
    from atlas.rerun_command import said

    assert said(2, rerun.Rerun("run", "Saved.", "Saved again.", exact=True)) == (
        "call 2 (run), sent exactly as recorded\nrecorded:\n    Saved.\nnow:\n    Saved again.\n"
    )
    missing = rerun.Rerun(
        "run", "A card.", "", exact=False, missing=["a picture (image/png, not kept)"]
    )
    assert said(1, missing).startswith(
        "call 1 (run), not exact: a picture (image/png, not kept) left out\n"
    )


def test_rerun_of_a_whole_run_says_each_step_and_where_it_parted() -> None:
    from atlas import rerun_run
    from atlas.rerun_command import said_whole

    again = rerun_run.WholeRerun("Saved.", "Not saved.", "interrupted")
    again.steps = [
        rerun_run.Step("UpdateMemory", {"action": "add"}, recorded=True),
        rerun_run.Step("crm_lookup", {"company": "Acme"}, recorded=False),
    ]
    again.diverged = again.steps[-1]

    assert said_whole(again) == (
        'answered from the Trace: UpdateMemory {"action": "add"}\n'
        'NOT IN THE TRACE: crm_lookup {"company": "Acme"}\n'
        "It went another way here, so the Rerun stopped.\n"
        "ended interrupted, $0.0000 of model calls"
        " (yours, not the rep's)\n"  # allow-word: rep - what atlas rerun prints
        "recorded:\n    Saved.\nnow:\n    Not saved.\n"
    )


def test_rerun_of_a_set_says_each_run_as_it_went() -> None:
    from atlas import rerun_run, trace_sets
    from atlas.rerun_command import said_set

    results = [
        trace_sets.Result("dana", "r1", "March.", "March.", None),
        trace_sets.Result("dana", "r2", "April.", "May.", None),
        trace_sets.Result("sam", "r3", "Saved.", "", rerun_run.Step("crm_lookup", {}, False)),
    ]

    assert said_set("release-42", results) == (
        "release-42: 3 run(s)\n"
        "dana r1: answered the same\n"
        "dana r2: answered differently\n"
        "sam r3: went another way: wanted crm_lookup\n"
    )


def test_an_admins_command_reads_the_servers_keys_unless_already_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas import trace_profiles

    keys = tmp_path / "keys.env"
    keys.write_text("LANGFUSE_PUBLIC_KEY=pk-lf-1\nOPENAI_API_KEY=sk-server\nnot a line\n")
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-mine")

    trace_profiles.server_keys(keys)

    assert os.environ["LANGFUSE_PUBLIC_KEY"] == "pk-lf-1"
    assert os.environ["OPENAI_API_KEY"] == "sk-mine"
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY")
