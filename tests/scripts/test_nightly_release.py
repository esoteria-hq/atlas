"""Tests for nightly desktop releases (`atlas/versions.py`, `scripts/publish_desktop.py`,
`scripts/release-artifacts.mjs`) and `desktop.long_frame` beats contract."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from atlas.api.contracts.desktop_beats import DesktopBeat
from atlas.versions import channel_version, older_than, stable_version
from scripts.publish_desktop import TARGETS, digest, plan_release, publish_to_folder

REPO = Path(__file__).resolve().parents[2]
COMMIT_A = "a" * 40
COMMIT_B = "b" * 40


def _write_win_target(root: Path, version: str, commit: str, body: bytes = b"installer") -> None:
    folder = root / "win32-x64"
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / f"Atlas-{version}-win32-x64.exe"
    exe.write_bytes(body)
    (folder / "release.json").write_text(
        json.dumps(
            {
                "version": version,
                "commit": commit,
                "platform": "win32",
                "arch": "x64",
                "release": True,
                "signed": False,
            }
        ),
        encoding="utf-8",
    )
    (folder / "latest.yml").write_text(
        yaml.safe_dump(
            {
                "version": version,
                "releaseName": commit,
                "files": [
                    {"url": exe.name, "sha512": digest(exe), "size": exe.stat().st_size},
                ],
            }
        ),
        encoding="utf-8",
    )


def test_versions_compare_nightly_and_stable_properly() -> None:
    assert channel_version("0.1.12", "stable") < channel_version(
        "0.1.13-nightly.20261211.1", "nightly"
    )
    assert channel_version("0.1.13-nightly.20261211.1", "nightly") < channel_version(
        "0.1.13-nightly.20261211.2", "nightly"
    )
    assert channel_version("0.1.13-nightly.20261211.2", "nightly") < channel_version(
        "0.1.13", "nightly"
    )
    assert channel_version("0.1.13-nightly.1", "nightly") < channel_version(
        "0.1.13-nightly.2", "nightly"
    )
    with pytest.raises(ValueError):
        stable_version("0.1.13-nightly.1")
    with pytest.raises(ValueError):
        channel_version("0.1.13-nightly.1", "stable")
    with pytest.raises(ValueError):
        channel_version("0.1.13-canary.1", "nightly")

    assert older_than("0.1.10-nightly.1", "0.1.10") is True
    assert older_than("0.1.11-nightly.1", "0.1.10") is False
    assert older_than("0.1.11-beta.1", "0.1.10") is True


def test_publish_desktop_promotes_nightly_channel_and_blocks_downgrade(tmp_path: Path) -> None:
    stage1 = tmp_path / "stage1"
    stage2 = tmp_path / "stage2"
    feed = tmp_path / "feed"
    target = (TARGETS["win32-x64"],)

    _write_win_target(stage1, "0.1.13-nightly.20261211.1", COMMIT_A, b"v1")
    with pytest.raises(ValueError):
        plan_release(stage1, COMMIT_A, target, channel="stable")

    plan1 = plan_release(stage1, COMMIT_A, target, channel="nightly")
    assert plan1.channel == "nightly"
    assert plan1.manifests[0].key == "nightly/win32/x64/latest.yml"
    publish_to_folder(plan1, feed)
    assert (feed / "nightly/win32/x64/latest.yml").is_file()
    assert (feed / "nightly/win32/x64/Atlas-latest.exe").is_file()

    _write_win_target(stage2, "0.1.13-nightly.20261211.2", COMMIT_B, b"v2")
    plan2 = plan_release(stage2, COMMIT_B, target, channel="nightly")
    publish_to_folder(plan2, feed)

    with pytest.raises(ValueError, match="nightly promotion cannot downgrade"):
        publish_to_folder(plan1, feed)


def test_release_artifacts_update_feed_supports_nightly_channel() -> None:
    out = subprocess.run(
        [
            "node",
            "-e",
            (
                'import { updateFeed } from "./scripts/release-artifacts.mjs";'
                'console.log(JSON.stringify(updateFeed({ base: "https://updates.example.com", '
                'release: true, platform: "darwin", arch: "universal", channel: "nightly" })));'
            ),
        ],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert json.loads(out) == {
        "provider": "generic",
        "url": "https://updates.example.com/nightly/darwin/universal/",
    }


def test_release_artifacts_computes_nightly_version_and_validates_build_spec() -> None:
    script = (
        'import { nightlyVersion, releaseBuildSpec } from "./scripts/release-artifacts.mjs";'
        'const v = nightlyVersion({ baseVersion: "0.1.14", date: "20261211", runNumber: 42 });'
        'const nightly = releaseBuildSpec({ packageVersion: "0.1.14", versionOverride: v, '
        'channel: "nightly", smoke: false });'
        'const stable = releaseBuildSpec({ packageVersion: "0.1.14", versionOverride: "", '
        'channel: "stable", smoke: false });'
        'const smoke = releaseBuildSpec({ packageVersion: "0.1.14", versionOverride: "", '
        'channel: "stable", smoke: true });'
        'let badStable = "";'
        "try { releaseBuildSpec({ packageVersion: '0.1.14', versionOverride: v, "
        "channel: 'stable', smoke: false }); }"
        "catch (e) { badStable = e.message; }"
        'let badNightly = "";'
        "try { releaseBuildSpec({ packageVersion: '0.1.14', versionOverride: '0.1.14', "
        "channel: 'nightly', smoke: false }); }"
        "catch (e) { badNightly = e.message; }"
        "console.log(JSON.stringify({ v, nightly, stable, smoke, badStable, badNightly }));"
    )
    out = subprocess.run(
        ["node", "-e", script],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    data = json.loads(out)
    assert data["v"] == "0.1.15-nightly.20261211.42"
    assert data["nightly"] == {
        "channel": "nightly",
        "version": "0.1.15-nightly.20261211.42",
        "requireReleaseNotes": False,
    }
    assert data["stable"] == {
        "channel": "stable",
        "version": "0.1.14",
        "requireReleaseNotes": True,
    }
    assert data["smoke"] == {
        "channel": "stable",
        "version": "0.1.14",
        "requireReleaseNotes": False,
    }
    assert "stable" in data["badStable"].lower()
    assert "nightly" in data["badNightly"].lower()


def test_package_desktop_disables_prerelease_channel_detection() -> None:
    packaging = (REPO / "scripts" / "package-desktop.mjs").read_text(encoding="utf-8")
    assert "detectUpdateChannel: false" in packaging


def test_desktop_long_frame_beat_contract_accepts_summary() -> None:
    beat = DesktopBeat(
        kind="desktop.long_frame",
        at=1700000000.0,
        session_id=None,
        detail="kind=loaf frames=2 max_ms=180 total_ms=310 route=home",
    )
    assert beat.kind == "desktop.long_frame"
