"""A desktop build carries the IDs of Esoteria's desktop apps only when its environment has them:
the release workflow passes them from GitHub's secrets, and any other build carries none."""

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
WRITER = (ROOT / "scripts" / "esoteria-apps.mjs").as_uri()
NAMES = (
    "GOOGLE_DESKTOP_CLIENT_ID",
    "GOOGLE_DESKTOP_CLIENT_SECRET",
    "MS_DESKTOP_CLIENT_ID",
    "SLACK_DESKTOP_CLIENT_ID",
    "LINEAR_DESKTOP_CLIENT_ID",
    "ATLAS_GITHUB_DESKTOP_CLIENT_ID",
)


def carried(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    script = (
        f"import {{esoteriaApps}} from {WRITER!r};"
        f"console.log(JSON.stringify(esoteriaApps({json.dumps(env)})));"
    )
    return subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        check=False,
    )


def test_a_release_build_carries_each_id_its_environment_has() -> None:
    env = {name: f"made-up-{index}" for index, name in enumerate(NAMES)}

    done = carried({**env, "CSC_KEY_PASSWORD": "not-an-app-id"})

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == env


def test_a_build_without_them_carries_none() -> None:
    done = carried({"MS_DESKTOP_CLIENT_ID": "", "PATH": "/usr/bin"})

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {}


@pytest.mark.parametrize("value", ["made-up-id\n", "made up", "made-up-$(id)"])
def test_an_id_the_installer_would_leave_out_stops_the_build_without_showing_it(
    value: str,
) -> None:
    done = carried({"GOOGLE_DESKTOP_CLIENT_SECRET": value})

    assert done.returncode != 0
    assert "GOOGLE_DESKTOP_CLIENT_SECRET" in done.stderr
    assert value.strip() not in done.stderr


def test_the_release_workflow_gives_each_id_to_the_mac_build_alone() -> None:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "desktop-release.yml").read_text())
    [build] = [
        step
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if step.get("name") == "Build signed packages"
    ]

    assert {name: build["env"].get(name) for name in NAMES} == {
        name: f"${{{{ matrix.platform == 'darwin' && secrets.{name} || '' }}}}" for name in NAMES
    }
