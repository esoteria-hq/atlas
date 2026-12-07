"""The engine's limits that the cloud computer keeps too are the ones in
`cloud_computer/tests/shared_limits.json`, which the service's tests check its own against. The
Mac reads the engine's coding job limits from the generated contract (`CODING_JOBS`)."""

import json
from pathlib import Path

from atlas.coding_agent_kinds import LONGEST_JOB, MOST_RUNNING
from atlas.skills.catalog import MAX_FILE, MAX_FILES, MAX_PACKAGE

_SHARED = json.loads(
    (Path(__file__).parents[2] / "cloud_computer" / "tests" / "shared_limits.json").read_text()
)
_BOTH = "change the service's value and shared_limits.json with it: both sides check that file"


def test_a_coding_jobs_time_limit_is_the_cloud_computers() -> None:
    assert _SHARED["coding_job_seconds"] == LONGEST_JOB, _BOTH


def test_the_coding_jobs_one_agent_runs_at_once_are_the_cloud_computers() -> None:
    assert _SHARED["coding_jobs_at_once"] == MOST_RUNNING, _BOTH


def test_the_skill_catalogs_bounds_are_the_ones_the_cloud_computer_moves_skills_in_by() -> None:
    bounds = (MAX_FILES, MAX_FILE, MAX_PACKAGE)

    assert bounds == tuple(
        _SHARED["skill_package"][key] for key in ("files", "file_bytes", "bytes")
    ), _BOTH
