"""Every desktop release closes Electron's ways in, on each platform; a smoke build stays open for
verify-atlas."""

import json
import re
import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
MODULE = (ROOT / "scripts" / "desktop-fuses.mjs").as_uri()


def _fuses(release: bool) -> dict[str, bool] | None:
    script = (
        f"import {{ releaseFuses }} from {MODULE!r};"
        f" console.log(JSON.stringify(releaseFuses({json.dumps(release)})));"
    )
    done = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_every_release_closes_electrons_ways_in_and_loads_only_its_bundle() -> None:
    # Left open, `ELECTRON_RUN_AS_NODE=1 Atlas` runs any script as Atlas, with what the user granted
    # Atlas (on a Mac the microphone, Apple Events and Contacts).
    assert _fuses(True) == {
        "runAsNode": False,
        "enableNodeOptionsEnvironmentVariable": False,
        "enableNodeCliInspectArguments": False,
        "onlyLoadAppFromAsar": True,
        "enableEmbeddedAsarIntegrityValidation": True,
    }


def test_a_smoke_build_stays_open() -> None:
    # verify-atlas drives a smoke build through Chromium's debugging port.
    assert _fuses(False) is None


def test_no_part_of_the_app_runs_electron_as_node() -> None:
    """A release's Electron fuses turn RunAsNode and Node's options and inspector off."""
    sources = (ROOT / "desktop" / "src").rglob("*.ts")
    leaning = [
        str(path.relative_to(ROOT))
        for path in sources
        if re.search(r"ELECTRON_RUN_AS_NODE|NODE_OPTIONS", path.read_text())
    ]

    assert leaning == []
