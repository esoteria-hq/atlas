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
    done = subprocess.run(
        [sys.executable, "-c", "import sys, atlas.api.app; print('av' in sys.modules)"],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "ATLAS_HOME": str(isolated_home)},
    )
    assert done.stdout.splitlines()[-1] == "False", "the engine's app loaded av at its start"


SERVE = """
import gc, sys
from atlas.api import engine_stop
from atlas.cli import main

def told(how):
    print(how, gc.isenabled(), gc.get_freeze_count())

engine_stop.serve = lambda *_args, **_options: told("serving")
if sys.argv[1] == "broken":
    sys.modules["atlas.api.app"] = None
try:
    main(["serve"])
except ImportError:
    told("stopped")
"""


def _serve(home: Path, code: str) -> tuple[str, bool, int]:
    done = subprocess.run(
        [sys.executable, "-c", SERVE, code],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, "ATLAS_HOME": str(home)},
    )
    how, collecting, left_out = done.stdout.splitlines()[-1].split()
    return how, collecting == "True", int(left_out)


def test_the_engine_serves_with_its_loaded_code_left_out_of_garbage_collection(
    isolated_home: Path,
) -> None:
    how, collecting, left_out = _serve(isolated_home, "whole")

    assert (how, collecting) == ("serving", True)
    assert left_out > 100_000, "each full collection walks the engine's code again"


def test_an_engine_whose_code_cannot_load_leaves_garbage_collection_on(isolated_home: Path) -> None:
    how, collecting, left_out = _serve(isolated_home, "broken")

    assert (how, collecting) == ("stopped", True)
    assert left_out < 100_000
