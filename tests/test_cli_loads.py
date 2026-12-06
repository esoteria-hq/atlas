"""An `atlas` command loads only what it runs: a profile's own commands and `atlas trace` never
load the engine's app or its tools."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = ("atlas.api.app", "atlas.tools.registry", "atlas.harness.agent")

LOADED = """
import sys
from atlas.cli import main
try:
    main(sys.argv[1:])
finally:
    print("loaded:" + ",".join(name for name in {engine} if name in sys.modules))
"""


def _loaded(home: Path, *arguments: str) -> list[str]:
    done = subprocess.run(
        [sys.executable, "-c", LOADED.format(engine=ENGINE), *arguments],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "ATLAS_HOME": str(home)},
    )
    said = done.stdout.splitlines()[-1].removeprefix("loaded:")
    return [name for name in said.split(",") if name]


@pytest.mark.parametrize(
    "command",
    [
        ("migrate",),
        ("trace", "list"),
        ("trace", "cards"),
        ("lessons", "review"),
        ("cache",),
        ("cost",),
        ("rolodex", "accuracy"),
    ],
    ids=" ".join,
)
def test_a_profiles_own_command_runs_without_loading_the_engine(
    isolated_home: Path, command: tuple[str, ...]
) -> None:
    assert _loaded(isolated_home, *command) == []


def test_the_engine_starts_without_loading_ffmpeg(isolated_home: Path) -> None:
    """The engine's app loads no av, whose FFmpeg libraries, loaded for the first time, took 7.6 s
    of a fresh install's 17 s first engine start on a Mac: a meeting recording loads it when it is
    read."""
    done = subprocess.run(
        [sys.executable, "-c", "import sys, atlas.api.app; print('av' in sys.modules)"],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "ATLAS_HOME": str(isolated_home)},
    )
    assert done.stdout.splitlines()[-1] == "False", "the engine's app loaded av at its start"
