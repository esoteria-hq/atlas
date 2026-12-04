"""The git a Windows install carries, as a PC has none of its own: scripts/install.ps1 keeps
MinGit in <install>\\git\\<version>. Apart from atlas.paths, which names that folder but lists
none, so the tests that reach paths aren't chosen by every change (scripts/selected_tests.py)."""

import re
from pathlib import Path


def folders(git: Path) -> list[Path]:
    """Each version's cmd folder in `git`, where git.exe is, the newest first; none when `git`
    isn't there."""
    return sorted(
        git.glob("*/cmd"),
        key=lambda cmd: [int(n) for n in re.findall(r"\d+", cmd.parent.name)],
        reverse=True,
    )
