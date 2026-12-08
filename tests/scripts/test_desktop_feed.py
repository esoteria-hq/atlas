"""The feed a desktop build is told to update from (`scripts/release-artifacts.mjs`)."""

import json
import subprocess
from pathlib import Path
from typing import Any

from tests.waits import HANG_GUARD

MODULE = (Path(__file__).resolve().parents[2] / "scripts" / "release-artifacts.mjs").as_uri()
FEED = "https://downloads.example.com/atlas"


def _feed(**build: Any) -> subprocess.CompletedProcess[str]:
    script = (
        f"import {{ updateFeed }} from {MODULE!r};"
        f"console.log(JSON.stringify(updateFeed({json.dumps(build)})));"
    )
    return subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )


def test_a_release_updates_from_its_platform_and_chips_feed() -> None:
    done = _feed(base=f"{FEED}/", release=True, platform="linux", arch="x64")

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"provider": "generic", "url": f"{FEED}/stable/linux/x64/"}


def test_a_release_without_an_https_feed_is_refused() -> None:
    for base in (None, "http://downloads.example.com/atlas", "https://me:pw@example.com/atlas"):
        done = _feed(base=base, release=True, platform="linux", arch="x64")

        assert done.returncode != 0, base
        assert "ATLAS_DESKTOP_UPDATE_URL must be an HTTPS feed base" in done.stderr


def test_a_smoke_build_given_no_feed_has_none() -> None:
    done = _feed(base=None, release=False, platform="linux", arch="x64")

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) is None


def test_a_smoke_build_given_a_feed_updates_from_it() -> None:
    done = _feed(base=FEED, release=False, platform="linux", arch="x64")

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"provider": "generic", "url": f"{FEED}/stable/linux/x64/"}


def test_a_smoke_build_given_a_feed_not_over_https_is_refused() -> None:
    done = _feed(
        base="http://downloads.example.com/atlas", release=False, platform="linux", arch="x64"
    )

    assert done.returncode != 0
    assert "ATLAS_DESKTOP_UPDATE_URL must be an HTTPS feed base" in done.stderr
