"""Unit tests for `atlas/api/engine_file_changes.py`: files.write, files.patch, files.change,
OS Trash (FreeDesktop Trash and mocked Windows Recycle Bin), bounded BFS secret checks, Obsidian
vault refusals, startup/shell-rc refusals, and whole-disk gating."""

import base64
import ctypes
import hashlib
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from atlas import paths
from atlas.api import engine_file_changes
from atlas.api.engine_files import EngineFiles
from atlas.devices.devices import Refused

pytestmark = pytest.mark.anyio


@pytest.fixture
def home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    for folder in ("Desktop", "Documents", "Downloads"):
        (home / folder).mkdir(parents=True)
    return home


@pytest.fixture
def files(home: Path) -> EngineFiles:
    return EngineFiles("linux", home, name="Framework")


def _b64(data: bytes | str) -> str:
    raw = data.encode() if isinstance(data, str) else data
    return base64.b64encode(raw).decode()


async def test_write_stages_chunks_assigns_free_name_and_replaces_via_trash(
    files: EngineFiles, home: Path
) -> None:
    upload = "abcdef01"
    part1 = await files.ask(
        "files.write",
        {
            "path": "~/Documents/report.md",
            "upload": upload,
            "offset": 0,
            "data": _b64("Hello "),
            "end": False,
            "replace": False,
        },
    )
    assert part1 == {"path": "~/Documents/report.md", "trashed": []}
    assert not (home / "Documents/report.md").exists()

    part2 = await files.ask(
        "files.write",
        {
            "path": "~/Documents/report.md",
            "upload": upload,
            "offset": 6,
            "data": _b64("world!"),
            "end": True,
            "replace": False,
        },
    )
    assert part2 == {"path": "~/Documents/report.md", "trashed": []}
    assert (home / "Documents/report.md").read_text() == "Hello world!"

    # Writing again without replace picks "report 2.md".
    second = await files.ask(
        "files.write",
        {
            "path": "~/Documents/report.md",
            "upload": "abcdef02",
            "offset": 0,
            "data": _b64("Second"),
            "end": True,
            "replace": False,
        },
    )
    assert second == {"path": "~/Documents/report 2.md", "trashed": []}
    assert (home / "Documents/report 2.md").read_text() == "Second"

    # Writing with replace=True moves the previous file to FreeDesktop Trash with .trashinfo.
    replaced = await files.ask(
        "files.write",
        {
            "path": "~/Documents/report.md",
            "upload": "abcdef03",
            "offset": 0,
            "data": _b64("Replaced"),
            "end": True,
            "replace": True,
        },
    )
    assert replaced == {"path": "~/Documents/report.md", "trashed": ["~/Documents/report.md"]}
    assert (home / "Documents/report.md").read_text() == "Replaced"
    trashed = home / ".local/share/Trash/files/report.md"
    info = home / ".local/share/Trash/info/report.md.trashinfo"
    assert trashed.read_text() == "Hello world!"
    assert "[Trash Info]" in info.read_text()
    assert "DeletionDate=" in info.read_text()


async def test_patch_replaces_exact_or_trimmed_and_checks_fingerprint(
    files: EngineFiles, home: Path
) -> None:
    target = home / "Documents/plan.md"
    initial = "alpha  \nbeta\nbeta\n"
    target.write_text(initial)
    good_fp = hashlib.sha256(initial.encode()).hexdigest()

    # Wrong fingerprint is refused as changed.
    with pytest.raises(Refused) as changed:
        await files.ask(
            "files.patch",
            {
                "path": "~/Documents/plan.md",
                "old_string": "alpha",
                "new_string": "ALPHA",
                "replace_all": False,
                "fingerprint": "0" * 64,
            },
        )
    assert changed.value.code == "changed"

    # Ambiguous match without replace_all is refused.
    with pytest.raises(Refused) as ambiguous:
        await files.ask(
            "files.patch",
            {
                "path": "~/Documents/plan.md",
                "old_string": "beta",
                "new_string": "BETA",
                "replace_all": False,
                "fingerprint": good_fp,
            },
        )
    assert ambiguous.value.code == "bad_request"

    # Trailing-space line match works and puts backup in Trash.
    res = await files.ask(
        "files.patch",
        {
            "path": "~/Documents/plan.md",
            "old_string": "alpha\nbeta",
            "new_string": "ALPHA\nbeta",
            "replace_all": False,
            "fingerprint": good_fp,
        },
    )
    assert res["replaced"] == 1
    assert res["trashed"] == ["~/Documents/plan.md"]
    assert target.read_text() == "ALPHA\nbeta\nbeta\n"
    assert (home / ".local/share/Trash/files/plan.md").read_text() == initial

    # replace_all replaces every occurrence.
    res_all = await files.ask(
        "files.patch",
        {
            "path": "~/Documents/plan.md",
            "old_string": "beta",
            "new_string": "BETA",
            "replace_all": True,
        },
    )
    assert res_all["replaced"] == 2
    assert target.read_text() == "ALPHA\nBETA\nBETA\n"


async def test_change_supports_make_folder_rename_move_copy_trash_and_replace(
    files: EngineFiles, home: Path
) -> None:
    made = await files.ask(
        "files.change",
        {
            "action": "make_folder",
            "path": "~/Documents",
            "to": None,
            "name": "Archive",
            "replace": False,
        },
    )
    assert made == {"path": "~/Documents/Archive", "trashed": []}
    assert (home / "Documents/Archive").is_dir()

    (home / "Documents/a.txt").write_text("one")
    renamed = await files.ask(
        "files.change",
        {
            "action": "rename",
            "path": "~/Documents/a.txt",
            "to": None,
            "name": "b.txt",
            "replace": False,
        },
    )
    assert renamed == {"path": "~/Documents/b.txt", "trashed": []}
    assert (home / "Documents/b.txt").read_text() == "one"

    copied = await files.ask(
        "files.change",
        {
            "action": "copy",
            "path": "~/Documents/b.txt",
            "to": "~/Documents/Archive",
            "name": None,
            "replace": False,
        },
    )
    assert copied == {"path": "~/Documents/Archive/b.txt", "trashed": []}
    assert (home / "Documents/Archive/b.txt").read_text() == "one"

    # Existing destination without replace refuses with exists.
    with pytest.raises(Refused) as exists:
        await files.ask(
            "files.change",
            {
                "action": "move",
                "path": "~/Documents/b.txt",
                "to": "~/Documents/Archive",
                "name": None,
                "replace": False,
            },
        )
    assert exists.value.code == "exists"

    # With replace=True, destination goes to Trash first.
    moved = await files.ask(
        "files.change",
        {
            "action": "move",
            "path": "~/Documents/b.txt",
            "to": "~/Documents/Archive",
            "name": None,
            "replace": True,
        },
    )
    assert moved == {"path": "~/Documents/Archive/b.txt", "trashed": ["~/Documents/Archive/b.txt"]}
    assert not (home / "Documents/b.txt").exists()

    # Trash removes the file into OS Trash.
    trashed = await files.ask(
        "files.change",
        {
            "action": "trash",
            "path": "~/Documents/Archive/b.txt",
            "to": None,
            "name": None,
            "replace": False,
        },
    )
    assert trashed == {
        "path": "~/Documents/Archive/b.txt",
        "trashed": ["~/Documents/Archive/b.txt"],
    }
    assert not (home / "Documents/Archive/b.txt").exists()


async def test_refuses_secrets_startup_obsidian_vaults_and_root_folders(
    files: EngineFiles, home: Path
) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("files:\n  whole_disk: true\n")

    (home / ".bashrc").write_text("export X=1")
    (home / ".config/autostart").mkdir(parents=True)
    (home / ".config/autostart/run.desktop").write_text("[Desktop Entry]")
    (home / "Documents/Vault/.obsidian").mkdir(parents=True)
    (home / "Documents/Vault/note.md").write_text("hi")

    for bad_path in ("~/.bashrc", "~/.config/autostart/run.desktop", "~/Documents/.env"):
        with pytest.raises(Refused) as refused:
            await files.ask(
                "files.write",
                {
                    "path": bad_path,
                    "upload": "abcdef10",
                    "offset": 0,
                    "data": _b64("pwn"),
                    "end": True,
                    "replace": True,
                    "whole_disk": True,
                },
            )
        assert refused.value.code == "off_limits", bad_path

    # Obsidian vault refused.
    with pytest.raises(Refused) as vault_refused:
        await files.ask(
            "files.patch",
            {
                "path": "~/Documents/Vault/note.md",
                "old_string": "hi",
                "new_string": "bye",
                "replace_all": False,
            },
        )
    assert vault_refused.value.code == "bad_request"
    assert "Obsidian" in vault_refused.value.message

    # Home folder and root folders refused.
    for root in ("~", "~/Documents"):
        with pytest.raises(Refused) as root_refused:
            await files.ask(
                "files.change",
                {
                    "action": "trash",
                    "path": root,
                    "to": None,
                    "name": None,
                    "replace": False,
                    "whole_disk": True,
                },
            )
        assert root_refused.value.code == "bad_request", root


async def test_why_left_as_is_refuses_folder_with_secrets_unreadable_or_too_many_entries(
    files: EngineFiles, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Folder containing a secret file.
    (home / "Documents/bundle").mkdir()
    (home / "Documents/bundle/.env").write_text("SECRET=1")
    with pytest.raises(Refused) as secret_err:
        await files.ask(
            "files.change",
            {
                "action": "trash",
                "path": "~/Documents/bundle",
                "to": None,
                "name": None,
                "replace": False,
            },
        )
    assert secret_err.value.code == "off_limits"

    # Folder exceeding bounded BFS cap.
    (home / "Documents/many").mkdir()
    for i in range(6):
        (home / f"Documents/many/f{i}.txt").write_text("x")
    monkeypatch.setattr(engine_file_changes, "MOST_LOOKED", 4)
    with pytest.raises(Refused) as big_err:
        await files.ask(
            "files.change",
            {
                "action": "trash",
                "path": "~/Documents/many",
                "to": None,
                "name": None,
                "replace": False,
            },
        )
    assert big_err.value.code == "bad_request"
    assert "too many" in big_err.value.message

    # Folder holding an unreadable subfolder (simulate via scandir raising PermissionError).
    (home / "Documents/locked/sub").mkdir(parents=True)
    real_scandir = os.scandir

    def fake_scandir(path: Any = ".") -> Any:
        if str(path).endswith("locked/sub"):
            raise PermissionError("denied")
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", fake_scandir)
    with pytest.raises(Refused) as unreadable_err:
        await files.ask(
            "files.change",
            {
                "action": "trash",
                "path": "~/Documents/locked",
                "to": None,
                "name": None,
                "replace": False,
            },
        )
    assert unreadable_err.value.code == "bad_request"
    assert "look inside" in unreadable_err.value.message


async def test_cross_device_trash_refuses_rather_than_deleting_permanently(
    files: EngineFiles, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    victim = home / "Documents/keep.txt"
    victim.write_text("important")
    real_stat = os.stat

    def fake_stat(path: Any, *args: Any, **kwargs: Any) -> Any:
        st = real_stat(path, *args, **kwargs)
        if "Trash" in str(path):
            return SimpleNamespace(st_dev=st.st_dev + 999, st_size=st.st_size)
        return st

    monkeypatch.setattr(os, "stat", fake_stat)
    with pytest.raises(Refused) as refused:
        await files.ask(
            "files.change",
            {
                "action": "trash",
                "path": "~/Documents/keep.txt",
                "to": None,
                "name": None,
                "replace": False,
            },
        )
    assert refused.value.code == "bad_request"
    assert "permanently delete" in refused.value.message
    assert victim.read_text() == "important"


async def test_windows_recycle_bin_path_with_mocked_shfileoperationw(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    win_files = EngineFiles("win32", home, name="This PC")
    target = home / "Documents/doc.txt"
    target.write_text("windows doc")
    calls: list[int] = []

    def fake_sh_file_op(op_ref: Any) -> int:
        op = op_ref._obj
        calls.append(int(op.fFlags))
        # Simulate Recycle Bin moving the file out of place.
        os.unlink(str(op.pFrom).rstrip("\0"))
        return 0

    fake_shell32 = SimpleNamespace(SHFileOperationW=fake_sh_file_op)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(shell32=fake_shell32), raising=False)

    res = await win_files.ask(
        "files.change",
        {
            "action": "trash",
            "path": "~/Documents/doc.txt",
            "to": None,
            "name": None,
            "replace": False,
        },
    )
    assert res == {"path": "~/Documents/doc.txt", "trashed": ["~/Documents/doc.txt"]}
    assert len(calls) == 1
    assert calls[0] & 0x0040  # FOF_ALLOWUNDO
    assert not target.exists()

    # Non-zero SHFileOperationW return refuses without deleting.
    target2 = home / "Documents/keep.txt"
    target2.write_text("keep")

    def fail_sh_file_op(_op: Any) -> int:
        return 120

    monkeypatch.setattr(
        ctypes,
        "windll",
        SimpleNamespace(shell32=SimpleNamespace(SHFileOperationW=fail_sh_file_op)),
        raising=False,
    )
    with pytest.raises(Refused) as refused:
        await win_files.ask(
            "files.change",
            {
                "action": "trash",
                "path": "~/Documents/keep.txt",
                "to": None,
                "name": None,
                "replace": False,
            },
        )
    assert refused.value.code == "bad_request"
    assert "Recycle Bin" in refused.value.message
    assert target2.read_text() == "keep"


async def test_patch_trailing_whitespace_fallback_counts_non_overlapping_matches(
    files: EngineFiles, home: Path
) -> None:
    target = home / "Documents/overlap.txt"
    initial = "a \na \na\n"
    target.write_text(initial)
    fp = hashlib.sha256(initial.encode()).hexdigest()

    single = await files.ask(
        "files.patch",
        {
            "path": "~/Documents/overlap.txt",
            "old_string": "a\na",
            "new_string": "b",
            "replace_all": False,
            "fingerprint": fp,
        },
    )
    assert single["replaced"] == 1
    assert target.read_text() == "b\na\n"

    target.write_text(initial)
    replaced_all = await files.ask(
        "files.patch",
        {
            "path": "~/Documents/overlap.txt",
            "old_string": "a\na",
            "new_string": "b",
            "replace_all": True,
            "fingerprint": fp,
        },
    )
    assert replaced_all["replaced"] == 1
    assert target.read_text() == "b\na\n"

    two_pairs = "a \na \na \na\n"
    target.write_text(two_pairs)
    fp2 = hashlib.sha256(two_pairs.encode()).hexdigest()
    with pytest.raises(Refused) as refused:
        await files.ask(
            "files.patch",
            {
                "path": "~/Documents/overlap.txt",
                "old_string": "a\na",
                "new_string": "b",
                "replace_all": False,
                "fingerprint": fp2,
            },
        )
    assert "matched 2 places" in refused.value.message

    both = await files.ask(
        "files.patch",
        {
            "path": "~/Documents/overlap.txt",
            "old_string": "a\na",
            "new_string": "b",
            "replace_all": True,
            "fingerprint": fp2,
        },
    )
    assert both["replaced"] == 2
    assert target.read_text() == "b\nb\n"
