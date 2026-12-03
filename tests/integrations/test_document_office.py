"""LibreOffice conversions start from a profile already through its first start, never one that
anyone else could have changed, and always with macros at the highest security."""

import shutil
import sys
import tempfile
from pathlib import Path

import pytest

from atlas import paths
from atlas.integrations import document_office

pytestmark = pytest.mark.skipif(
    not shutil.which("soffice", path=paths.PROGRAMS), reason="needs LibreOffice"
)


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
    return document_office.convert(source, "pdf", root)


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
