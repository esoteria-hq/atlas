"""The engine's limits that the cloud computer keeps too are the ones in
`cloud_computer/tests/shared_limits.json`, which the service's tests check its own against."""

import json
import re
from pathlib import Path

from atlas.skills.catalog import MAX_FILE, MAX_FILES, MAX_PACKAGE
from atlas.tools.coding_job_views import LONGEST_JOB

_ROOT = Path(__file__).parents[2]
_SHARED = json.loads((_ROOT / "cloud_computer" / "tests" / "shared_limits.json").read_text())
_BOTH = "change the service's value and shared_limits.json with it: both sides check that file"


def test_a_coding_jobs_time_limit_is_the_cloud_computers() -> None:
    assert _SHARED["coding_job_seconds"] == LONGEST_JOB, _BOTH


def test_the_skill_catalogs_bounds_are_the_ones_the_cloud_computer_moves_skills_in_by() -> None:
    bounds = (MAX_FILES, MAX_FILE, MAX_PACKAGE)

    assert bounds == tuple(
        _SHARED["skill_package"][key] for key in ("files", "file_bytes", "bytes")
    ), _BOTH


def _mac_jobs_number(name: str) -> int:
    source = (_ROOT / "desktop" / "src" / "main" / "coding-jobs" / "jobs.ts").read_text()
    found = re.search(rf"\bconst {name} = ([\d_ *]+);", source)
    assert found, f"{name} is not in jobs.ts"
    value = 1
    for factor in found.group(1).replace("_", "").split("*"):
        value *= int(factor)
    return value


def test_the_macs_coding_job_time_limit_and_jobs_at_once_are_the_cloud_computers() -> None:
    assert _mac_jobs_number("LONGEST_MS") == _SHARED["coding_job_seconds"] * 1000
    assert _mac_jobs_number("MOST_RUNNING") == _SHARED["coding_jobs_at_once"]
