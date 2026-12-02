"""Only Esoteria's signed release is Atlas to macOS; any other build is Atlas Dev, with an app ID
of its own, so its rows in System Settings' permission lists never pass for Atlas's."""

import json
import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
IDENTITY = (ROOT / "scripts" / "desktop-identity.mjs").as_uri()


def _identity(signed: bool) -> dict[str, str]:
    script = (
        f"import {{desktopIdentity}} from {IDENTITY!r};"
        f"console.log(JSON.stringify(desktopIdentity({json.dumps(signed)})));"
    )
    done = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_signed_release_is_atlas() -> None:
    assert _identity(True) == {
        "appId": "ai.esoteria.atlas",
        "productName": "Atlas",
        "executableName": "Atlas",
    }


def test_a_build_without_the_release_signing_is_atlas_dev() -> None:
    assert _identity(False) == {
        "appId": "ai.esoteria.atlas.dev",
        "productName": "Atlas Dev",
        "executableName": "Atlas Dev",
    }


def test_packaging_names_no_app_id_of_its_own() -> None:
    """An app ID written into packaging would give every build it, a test build's included."""
    packaging = (ROOT / "scripts" / "package-desktop.mjs").read_text()
    assert "ai.esoteria.atlas" not in packaging
