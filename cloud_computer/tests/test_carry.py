"""Carrying an entry to another disk: a copy that fails is reported as itself, even when its
half-made copy can't be cleaned up; a copy in the trash is the service's alone, and a file moving
in keeps its permissions and modified time."""

import errno
import os
import stat
from pathlib import Path

import pytest

from cloud_computer import carry


def _fail(*_: object, **__: object) -> None:
    raise OSError(errno.EIO, "Input/output error")


def _cleanup_fails(_folder: int, _name: str, path: str) -> None:
    raise carry.OriginalLeft(path, "Permission denied")


@pytest.mark.parametrize("carried", ["folder", "file"])
def test_a_failed_copy_is_reported_even_when_its_cleanup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, carried: str
) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "notes.txt").write_text("Acme")
    monkeypatch.setattr(carry, "_copy", _fail)
    monkeypatch.setattr(carry, "_remove", _cleanup_fails)
    with pytest.raises(OSError) as raised:
        if carried == "folder":
            _carry_at(source, "notes.txt", target)
        else:
            carry.carry_file(
                source / "notes.txt", target / "notes.txt", tmp_path / "staging" / "copy"
            )

    assert raised.value.errno == errno.EIO
    assert (source / "notes.txt").read_text() == "Acme"


def test_a_copy_carried_to_the_trash_is_private(tmp_path: Path) -> None:
    source, target = tmp_path / "source", tmp_path / "trash"
    (source / "q3").mkdir(parents=True)
    target.mkdir()
    (source / "q3" / "leads.csv").write_text("Acme")
    os.chmod(source / "q3" / "leads.csv", 0o664)
    os.chmod(source / "q3", 0o775)

    _carry_at(source, "q3", target)

    assert _mode(target / "q3") == 0o700
    assert _mode(target / "q3" / "leads.csv") == 0o600
    assert (target / "q3" / "leads.csv").read_text() == "Acme"


def test_a_file_carried_into_the_home_folder_keeps_its_permissions_and_modified_time(
    tmp_path: Path,
) -> None:
    """The commands read it there as they did where it was."""
    source, home = tmp_path / "source", tmp_path / "home"
    source.mkdir()
    home.mkdir()
    (source / "leads.csv").write_text("Acme")
    os.chmod(source / "leads.csv", 0o664)
    os.utime(source / "leads.csv", (1_700_000_000, 1_700_000_000))

    carry.carry_file(source / "leads.csv", home / "leads (1).csv", tmp_path / "staging" / "copy")

    assert not (source / "leads.csv").exists()
    assert (home / "leads (1).csv").read_text() == "Acme"
    assert _mode(home / "leads (1).csv") == 0o664
    assert (home / "leads (1).csv").stat().st_mtime == 1_700_000_000
    assert sorted(p.name for p in home.iterdir()) == ["leads (1).csv"]


def _carry_at(source: Path, name: str, target: Path) -> None:
    source_fd = os.open(source, os.O_RDONLY | os.O_DIRECTORY)
    target_fd = os.open(target, os.O_RDONLY | os.O_DIRECTORY)
    try:
        carry.carry_at(source_fd, name, target_fd)
    finally:
        os.close(source_fd)
        os.close(target_fd)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)
