"""The desktop's installed packages are bun.lock's and nothing else.

`bun install --frozen-lockfile` adds and updates what the lockfile names but leaves a package the
lockfile dropped in node_modules, where it still resolves: after Vitest left the lockfile, a
worktree that had it installed failed the lint on every test file's `from "vitest"` while CI's
fresh install passed. So wherever the desktop's packages are installed or checked (sync-main, the
desktop's checks in `scripts/check` and `scripts/check changed`, so the push hook and the Stop
hook), node_modules is installed afresh when it holds a package bun.lock doesn't, then brought up
to the lockfile.

    python3 scripts/desktop_packages.py [desktop dir]
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def locked(desktop: Path) -> set[str]:
    """Every package path bun.lock installs, as its keys name them: `react`, `@scope/name`, and a
    copy nested under the package that needs it, `parent/child`."""
    text = (desktop / "bun.lock").read_text()
    # bun.lock is JSON with trailing commas.
    lock = json.loads(re.sub(r",(\s*[}\]])", r"\1", text))
    return set(lock.get("packages", {}))


def installed(modules: Path, under: str = "") -> list[str]:
    """Every package in a node_modules folder and the node_modules nested in each, as lock keys."""
    names: list[str] = []
    if not modules.is_dir():
        return names
    for entry in sorted(modules.iterdir()):
        # .bin, .cache and the like are the installer's and tools' own.
        if entry.name.startswith("."):
            continue
        packages = (
            sorted(entry.iterdir()) if entry.name.startswith("@") and entry.is_dir() else [entry]
        )
        for package in packages:
            name = f"{under}{package.relative_to(modules).as_posix()}"
            names.append(name)
            names += installed(package / "node_modules", f"{name}/")
    return names


def strays(desktop: Path) -> list[str]:
    """The installed packages bun.lock doesn't name."""
    keep = locked(desktop)
    return [name for name in installed(desktop / "node_modules") if name not in keep]


def install(desktop: Path, bun: Path) -> bool:
    """Makes node_modules exactly bun.lock's, saying what it did; False when the install fails."""
    modules = desktop / "node_modules"
    extra = strays(desktop)
    if extra:
        shown = ", ".join(extra[:5]) + (f" and {len(extra) - 5} more" if len(extra) > 5 else "")
        print(f"desktop/node_modules holds packages bun.lock doesn't ({shown}): installing afresh")
        shutil.rmtree(modules)
    elif not modules.is_dir():
        print("desktop/node_modules is missing: installing it")
    # Adds and updates what the lockfile names; on a node_modules that already matches, a no-op.
    run = subprocess.run(
        [str(bun), "install", "--frozen-lockfile", "--silent"], cwd=desktop, check=False
    )
    return run.returncode == 0


def main() -> int:
    desktop = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "desktop"
    )
    bun = shutil.which("bun")
    if bun is None:
        print("bun is missing: node scripts/install-bun.mjs (it installs to ~/.bun/bin)")
        return 1
    return 0 if install(desktop, Path(bun)) else 1


if __name__ == "__main__":
    sys.exit(main())
