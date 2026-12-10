"""Differential proof test: holds real Python `OffLimits.__call__` and `resolve` to every row of
the Lean 4 truth table (`formal/off_limits/table.json`)."""

import json
from pathlib import Path

import pytest

from atlas.api.engine_file_reach import Reach, Root, resolve
from atlas.devices.devices import Refused
from atlas.devices.local_folders import Folder, OffLimits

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
    outside_confined: bool,
) -> tuple[OffLimits, str]:
    """Build a concrete `OffLimits` instance and path matching the exact six boolean facts."""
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
    confined_to = "/home/standin" if outside_confined else None
    policy = OffLimits(
        roots=roots,
        secrets={".ssh": ((),)},
        mounted=mounted,
        atlas_home=atlas_effective,
        fold=str,
        confined_to=confined_to,
    )
    return policy, path


def test_real_off_limits_matches_lean_truth_table_on_all_64_combinations() -> None:
    rows = TABLE["path_facts"]
    assert len(rows) == 64
    for row in rows:
        policy, path = _policy_and_path(
            secret_name=row["secret_name"],
            below_secret=row["below_secret"],
            in_roots=row["in_roots"],
            in_mounted=row["in_mounted"],
            in_atlas_home=row["in_atlas_home"],
            outside_confined=row["outside_confined"],
        )
        assert policy(path) is row["off_limits"], f"mismatch for {row} on {path}"


def test_resolve_with_whole_disk_enforces_off_limits_and_stand_in_confinement(
    tmp_path: Path,
) -> None:
    standin = tmp_path / "standin"
    real_home = tmp_path / "real_home"
    (standin / "Documents").mkdir(parents=True)
    (standin / "work").mkdir(parents=True)
    (standin / ".ssh").mkdir(parents=True)
    (real_home / "private").mkdir(parents=True)

    doc = standin / "Documents/plan.md"
    outside = standin / "work/notes.md"
    secret = standin / ".ssh/id_rsa"
    escaped = real_home / "private/diary.md"
    link_to_secret = standin / "work/link_secret"
    link_to_real = standin / "work/link_escape"
    for f in (doc, outside, secret, escaped):
        f.write_text("x")
    link_to_secret.symlink_to(secret)
    link_to_real.symlink_to(escaped)

    policy = OffLimits.of("linux", standin, account_home=real_home)
    docs_real = str((standin / "Documents").resolve())
    reach = Reach(
        home=str(standin.resolve()),
        roots=[
            Root(Folder("documents", "Documents", standin / "Documents"), docs_real, "~/Documents")
        ],
        on=frozenset({"documents"}),
        off_limits=policy,
    )

    # Without whole_disk: only enabled root resolves.
    assert resolve(reach, "~/Documents/plan.md", "Framework", whole_disk=False) == str(
        doc.resolve()
    )
    with pytest.raises(Refused) as refused:
        resolve(reach, "~/work/notes.md", "Framework", whole_disk=False)
    assert refused.value.code == "bad_request"

    # With whole_disk: paths inside stand-in home resolve; secrets and escapes stay off-limits.
    assert resolve(reach, "~/work/notes.md", "Framework", whole_disk=True) == str(outside.resolve())
    for blocked in (
        "~/.ssh/id_rsa",
        "~/work/link_secret",
        "~/work/link_escape",
        str(escaped),
    ):
        with pytest.raises(Refused) as refused:
            resolve(reach, blocked, "Framework", whole_disk=True)
        assert refused.value.code == "off_limits", blocked
