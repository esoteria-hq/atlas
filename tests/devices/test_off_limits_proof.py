"""Differential proof test: holds real Python `OffLimits.__call__` to every row of the
Lean 4 truth table (`formal/off_limits/table.json`)."""

import json
from pathlib import Path

from atlas.devices.local_folders import OffLimits

TABLE = json.loads(
    (Path(__file__).resolve().parents[2] / "formal/off_limits/table.json").read_text()
)


def _policy_and_path(
    *,
    secret_name: bool,
    below_secret: bool,
    in_roots: bool,
    in_mounted: bool,
    in_atlas_home: bool,
) -> tuple[OffLimits, str]:
    """Build a concrete `OffLimits` instance and path matching the exact five boolean facts."""
    atlas_home = "/home/user/.atlas"
    mounted = f"{atlas_home}/documents" if (in_mounted or in_atlas_home) else "/home/user/mounted"
    if in_mounted:
        base = mounted
        atlas_effective = atlas_home if in_atlas_home else "/home/user/other-atlas"
    elif in_atlas_home:
        base = f"{atlas_home}/data"
        atlas_effective = atlas_home
    else:
        base = "/home/user/work"
        atlas_effective = atlas_home

    folder = f"{base}/.ssh" if below_secret else f"{base}/notes"
    filename = ".env" if secret_name else "readme.md"
    path = f"{folder}/{filename}"
    roots = (folder,) if in_roots else ("/home/user/.unrelated",)
    policy = OffLimits(
        roots=roots,
        secrets={".ssh": ((),)},
        mounted=mounted,
        atlas_home=atlas_effective,
        fold=str,
    )
    return policy, path


def test_real_off_limits_matches_lean_truth_table_on_all_32_combinations() -> None:
    rows = TABLE["path_facts"]
    assert len(rows) == 32
    for row in rows:
        policy, path = _policy_and_path(
            secret_name=row["secret_name"],
            below_secret=row["below_secret"],
            in_roots=row["in_roots"],
            in_mounted=row["in_mounted"],
            in_atlas_home=row["in_atlas_home"],
        )
        assert policy(path) is row["off_limits"], f"mismatch for {row} on {path}"
