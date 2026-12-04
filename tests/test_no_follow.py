import errno
import os
import sys
from pathlib import Path

import pytest

from atlas import no_follow


def _link(at: Path, to: Path) -> None:
    """A link at `at` to the folder `to`: a junction on Windows, which needs no privilege there."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


def test_a_file_reads_back_its_exact_bytes(tmp_path: Path) -> None:
    path = tmp_path / "kept"
    path.write_bytes(b"one\r\ntwo\n\x1a three")
    with os.fdopen(no_follow.open_file(path, os.O_RDONLY), "rb") as stream:
        assert stream.read() == b"one\r\ntwo\n\x1a three"


def test_a_missing_file_is_made_when_asked(tmp_path: Path) -> None:
    os.close(no_follow.open_file(tmp_path / "made.lock", os.O_RDWR | os.O_CREAT, 0o600))
    assert (tmp_path / "made.lock").is_file()


def test_a_linked_folder_is_refused_as_the_file(tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()
    _link(tmp_path / "kept", tmp_path / "elsewhere")
    with pytest.raises(OSError) as refused:
        no_follow.open_file(tmp_path / "kept", os.O_RDONLY)
    assert refused.value.errno == errno.ELOOP


def test_a_link_to_a_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / "secret").write_text("not yours")
    try:
        (tmp_path / "kept").symlink_to(tmp_path / "secret")
    except OSError:
        pytest.skip("this Windows account may not make a symbolic link")
    for flags in (os.O_RDONLY, os.O_RDWR | os.O_CREAT):
        with pytest.raises(OSError) as refused:
            no_follow.open_file(tmp_path / "kept", flags)
        assert refused.value.errno == errno.ELOOP


def test_a_file_under_a_linked_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "root" / "real").mkdir(parents=True)
    (tmp_path / "root" / "real" / "SKILL.md").write_text("mine")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "SKILL.md").write_text("not yours")
    _link(tmp_path / "root" / "linked", tmp_path / "elsewhere")

    with os.fdopen(no_follow.open_within(tmp_path / "root", "real/SKILL.md"), "rb") as stream:
        assert stream.read() == b"mine"
    with pytest.raises(OSError) as refused:
        no_follow.open_within(tmp_path / "root", "linked/SKILL.md")
    assert refused.value.errno in (errno.ELOOP, errno.ENOTDIR)
