"""`atlas rerun`, which sends a recorded call, a whole run or a set of runs again."""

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
