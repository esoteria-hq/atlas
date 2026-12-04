"""The release's check of a packaged Atlas: the version and commit it runs, its coding skills, and
its native helper wherever Atlas has one (Linux has none yet, desktop/native/contract.md)."""

import importlib.util
import json
import stat
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "verify-desktop-package.py"
_SPEC = importlib.util.spec_from_file_location("verify_desktop_package", _SCRIPT)
assert _SPEC and _SPEC.loader
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
verify = _MODULE.verify

COMMIT = "c" * 40


def packaged(tmp_path: Path, **report: object) -> Path:
    """A stand-in packaged app: run with --atlas-package-smoke <file>, it writes `report` there."""
    running = {
        "version": "0.5.0",
        "identityVersion": "0.5.0",
        "build": COMMIT,
        "helper": True,
        "codingSkills": True,
        "platform": "darwin",
    } | report
    app = tmp_path / "Atlas"
    app.write_text(
        "#!/usr/bin/env python3\nimport sys\n"
        f"open(sys.argv[2], 'w').write({json.dumps(json.dumps(running))})\n"
    )
    app.chmod(app.stat().st_mode | stat.S_IEXEC)
    return app


def test_a_mac_package_with_its_helper_passes(tmp_path: Path) -> None:
    verify(packaged(tmp_path), "0.5.0", COMMIT)


def test_a_mac_package_without_its_helper_fails(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not match"):
        verify(packaged(tmp_path, helper=False), "0.5.0", COMMIT)


def test_a_linux_package_has_no_helper_to_carry(tmp_path: Path) -> None:
    verify(packaged(tmp_path, platform="linux", helper=False), "0.5.0", COMMIT)


def test_a_linux_package_of_another_commit_fails(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not match"):
        verify(packaged(tmp_path, platform="linux", helper=False, build="d" * 40), "0.5.0", COMMIT)
