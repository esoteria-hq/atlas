"""The file times CI deals its test shards by: the latest full run's, or the committed ones.

Every push to main keeps the times its green merge-queue run recorded (test-times.yml), the
engine's and the desktop's, as a cache on main that every CI run can read. A run's `changes` job
takes the newest it can reach into one folder and hands the folder to every shard as an artifact
of the run, so all of a run's shards deal by the same times: a file can't fall between two
shards' deals, or into both, and the desktop's shards can be checked to have run every test
file once (scripts/desktop_shards_ran.py). With no full run's times reachable (none kept yet, or
the cache expired), the committed tests/durations.json and desktop/tests/bun-durations.json
deal, and the run says so.

    python3 scripts/shard_times.py chosen <folder> [<cache key matched>]
        In `changes`: writes the folder's source, says which times deal, and puts the engine's
        over tests/durations.json for the selection's plan.
    python3 scripts/shard_times.py use <folder>
        In a shard: puts the folder's times over the committed files and says whose they are.
    python3 scripts/shard_times.py keep <folder> <run id> <commit>
        In test-times.yml, after scripts/durations_from_ci.py: copies the times it wrote into
        the folder the cache keeps.
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Each file's place in the repo, and its name in the folder the cache and the artifact keep.
ENGINE, DESKTOP = "engine.json", "desktop.json"
FILES = {
    ENGINE: ROOT / "tests" / "durations.json",
    DESKTOP: ROOT / "desktop" / "tests" / "bun-durations.json",
}
# The artifact a run's `changes` hands the folder to its shards in (ci.yml).
ARTIFACT = "shard-times"
SOURCE = "source.txt"
COMMITTED = "committed"


def chosen(folder: Path, matched: str) -> str:
    """The folder's times as `changes` found them: a full run's when the cache restored some,
    else none, which the shards read as the committed ones. What the run says about them."""
    folder.mkdir(parents=True, exist_ok=True)
    whole = matched and all((folder / name).is_file() for name in FILES)
    if not whole:
        for name in (*FILES, SOURCE):
            (folder / name).unlink(missing_ok=True)
        (folder / SOURCE).write_text(COMMITTED + "\n")
        return (
            "::warning title=Shard times::No full run's file times could be reached, so the "
            "shards are dealt by the committed tests/durations.json and "
            "desktop/tests/bun-durations.json, which may be out of date."
        )
    kept = (folder / SOURCE).read_text().strip() if (folder / SOURCE).is_file() else matched
    (folder / SOURCE).write_text(kept + "\n")
    return f"::notice title=Shard times::The shards are dealt by the file times of {kept}."


def use(folder: Path) -> str:
    """The run's times over the committed files, when `changes` found a full run's; what the
    shard says about whose times it deals by."""
    source = (folder / SOURCE).read_text().strip() if (folder / SOURCE).is_file() else ""
    if not source:
        sys.exit(
            f"shard_times: {folder} holds no {SOURCE}; the changes job hands it to every shard"
        )
    if source == COMMITTED:
        return "Shard times: the committed files (no full run's times could be reached)."
    for name, place in FILES.items():
        if place.parent.is_dir():
            shutil.copyfile(folder / name, place)
    return f"Shard times: {source}."


def keep(folder: Path, run: str, commit: str) -> None:
    """The times durations_from_ci.py wrote from `run`, in the folder test-times.yml caches."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, place in FILES.items():
        shutil.copyfile(place, folder / name)
    (folder / SOURCE).write_text(f"merge-queue run {run} of {commit}\n")


def main(argv: Sequence[str] | None = None) -> None:
    arguments = list(sys.argv[1:] if argv is None else argv)
    match arguments:
        case ["chosen", folder, *matched] if len(matched) <= 1:
            print(chosen(Path(folder), matched[0] if matched else ""))
            use(Path(folder))
        case ["use", folder]:
            print(use(Path(folder)))
        case ["keep", folder, run, commit]:
            keep(Path(folder), run, commit)
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
