"""The service's limits that the engine keeps too are the ones in `tests/shared_limits.json`, which
the engine's tests check its own against."""

import json
from pathlib import Path

from cloud_computer import moving_in
from cloud_computer.coding_receipts import MOST_RUNNING
from cloud_computer.terminal import LONGEST_MANAGED_SECONDS

_SHARED = json.loads((Path(__file__).parent / "shared_limits.json").read_text())
_BOTH = "change the engine's value and tests/shared_limits.json with it: both sides check that file"


def test_a_coding_jobs_time_limit_is_the_engines() -> None:
    assert _SHARED["coding_job_seconds"] == LONGEST_MANAGED_SECONDS, _BOTH


def test_the_coding_jobs_one_agent_runs_at_once_are_the_engines() -> None:
    assert _SHARED["coding_jobs_at_once"] == MOST_RUNNING, _BOTH


def test_a_moved_skill_packages_bounds_are_the_engines_catalogs() -> None:
    bounds = (moving_in.SKILL_FILES, moving_in.SKILL_FILE_BYTES, moving_in.SKILL_BYTES)

    assert bounds == tuple(
        _SHARED["skill_package"][key] for key in ("files", "file_bytes", "bytes")
    ), _BOTH
