"""Windows compatibility for cloud_computer's downloads, uploads, worker environment and CLI."""

import asyncio
import os
import stat
from pathlib import Path

import pytest

from cloud_computer import (
    browser_download_files,
    browser_run_code,
    browser_uploads,
    cli,
    files,
)
from cloud_computer.files import Files, NoSuchFile


def test_completed_files_links_without_follow_symlinks_when_unsupported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    (downloads / "abc-123").write_bytes(b"hello")

    real_link = os.link

    def windows_like_link(src: str, dst: str, **kwargs: object) -> None:
        if "follow_symlinks" in kwargs:
            raise NotImplementedError("link: follow_symlinks unavailable on this platform")
        real_link(src, dst)

    monkeypatch.setattr(browser_download_files, "OPENS_FOLDERS", False)
    without_link = set(os.supports_follow_symlinks) - {os.link}
    monkeypatch.setattr(os, "supports_follow_symlinks", without_link)
    monkeypatch.setattr(os, "link", windows_like_link)

    kept = browser_download_files.completed_files(downloads, {"abc-123": "report.csv"}, {"abc-123"})

    assert kept == ["report.csv"]
    assert (downloads / "report.csv").read_bytes() == b"hello"
    assert not (downloads / "abc-123").exists()


def test_files_artifact_works_without_dir_fd_and_refuses_symlinks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    nested = downloads / "sub"
    nested.mkdir()
    target = nested / "notes.txt"
    target.write_bytes(b"atlas-data")
    outside = tmp_path / "secret.txt"
    outside.write_bytes(b"secret")
    link = downloads / "escape.txt"
    link.symlink_to(outside)

    monkeypatch.setattr(files, "OPENS_FOLDERS", False)
    monkeypatch.delattr(os, "O_DIRECTORY", raising=False)
    monkeypatch.delattr(os, "O_NONBLOCK", raising=False)

    store = Files(downloads, work=None)
    artifact = store.artifact("downloads/sub/notes.txt")
    assert artifact.name == "notes.txt"
    assert artifact.content == b"atlas-data"

    with pytest.raises(NoSuchFile):
        store.artifact("downloads/escape.txt")


def test_upload_staging_keeps_copies_removable_on_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    (downloads / "file.txt").write_bytes(b"payload")
    staging = tmp_path / "staging"

    monkeypatch.setattr(browser_uploads.sys, "platform", "win32")

    async def exercise() -> int:
        attachments = browser_uploads.Attachments(staging)
        async with attachments.stage(Files(downloads, work=None), ["downloads/file.txt"]) as copies:
            mode = (await asyncio.to_thread(Path(copies[0]).stat)).st_mode
        await attachments.close()
        return mode

    mode = asyncio.run(exercise())
    assert mode & stat.S_IWUSR, "staged copy stays writable on Windows so cleanup does not fail"


def test_browser_run_code_environment_keeps_windows_system_vars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", r"C:\Windows\System32")
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    monkeypatch.setenv("COMSPEC", r"C:\Windows\System32\cmd.exe")
    monkeypatch.setenv("SECRET_TOKEN", "do-not-pass")

    env = browser_run_code.worker_environment(r"C:\scratch", platform="win32")

    assert env["SYSTEMROOT"] == r"C:\Windows"
    assert env["COMSPEC"] == r"C:\Windows\System32\cmd.exe"
    assert env["TEMP"] == r"C:\scratch"
    assert env["TMP"] == r"C:\scratch"
    assert "SECRET_TOKEN" not in env


def test_browser_limit_auto_works_without_os_sysconf(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(os, "sysconf", raising=False)
    monkeypatch.setattr(cli, "_physical_memory_bytes", lambda: 8 * 1024**3)

    assert cli.browser_limit("auto") == 4
