"""LibreOffice conversions start from a profile already through its first start, never one that
anyone else could have changed, and always with macros at the highest security."""

import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from atlas.integrations import document_office, file_text

pytestmark = pytest.mark.skipif(file_text.office_program() is None, reason="needs LibreOffice")


@pytest.fixture
def temporary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """This test's own temporary folder, where the started profile is kept."""
    folder = tmp_path / "tmp"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(folder))
    return folder


def _converted(tmp_path: Path, name: str) -> Path:
    source = tmp_path / f"{name}.txt"
    source.write_text("Acme renews 40 seats.\n")
    root = tmp_path / name
    root.mkdir()
    return document_office.convert(source, "pdf", root, office=file_text.office_program())


def test_each_conversion_copies_one_started_profile_with_macros_at_the_highest_security(
    tmp_path: Path, temporary: Path
) -> None:
    first = _converted(tmp_path, "first")
    second = _converted(tmp_path, "second")

    assert first.read_bytes().startswith(b"%PDF") and second.read_bytes().startswith(b"%PDF")
    (kept,) = temporary.glob("atlas-office-profile-*")
    # Windows keeps no mode bits; its temporary folder is closed to other users instead.
    assert sys.platform == "win32" or kept.stat().st_mode & 0o077 == 0
    for converted in (first, second):
        settings = (converted.parent / "profile/user/registrymodifications.xcu").read_text()
        assert 'oor:name="MacroSecurityLevel"' in settings and "<value>3</value>" in settings


@pytest.mark.skipif(
    sys.platform == "win32", reason="each Windows user's temporary folder is closed to the others"
)
def test_a_kept_profile_anyone_else_can_change_is_never_copied(
    tmp_path: Path, temporary: Path
) -> None:
    _converted(tmp_path, "first")
    (kept,) = temporary.glob("atlas-office-profile-*")
    (kept / "planted").write_text("set by someone else")
    kept.chmod(0o777)

    converted = _converted(tmp_path, "second")

    assert converted.read_bytes().startswith(b"%PDF")
    assert not (converted.parent / "profile/planted").exists()


def _closed_to_us(folder: Path) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["icacls", str(folder), "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F"],
            check=True,
            capture_output=True,
        )
    else:
        folder.chmod(0)


def _open_to_us(folder: Path) -> None:
    if sys.platform == "win32":
        subprocess.run(["icacls", str(folder), "/reset"], check=True, capture_output=True)
    else:
        folder.chmod(0o700)


def test_a_kept_profile_this_user_cant_read_is_passed_over_and_the_file_still_converts(
    tmp_path: Path, temporary: Path
) -> None:
    # As one an administrator's PowerShell made in the same user's temporary folder is to the
    # user's normal rights under UAC.
    _converted(tmp_path, "first")
    (kept,) = temporary.glob("atlas-office-profile-*")
    _closed_to_us(kept)
    try:
        converted = _converted(tmp_path, "second")
    finally:
        _open_to_us(kept)

    assert converted.read_bytes().startswith(b"%PDF")
