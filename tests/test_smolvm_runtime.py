"""Tests for smolvm runtime preflight, discovery, and SHA-256-verified on-demand download."""

import hashlib
import io
import os
import tarfile
import zipfile
from pathlib import Path

import pytest

from atlas import smolvm_runtime
from atlas.smolvm_runtime import (
    PinnedRelease,
    PlatformProbe,
    SmolvmUnavailable,
    ensure_smolvm,
    find_installed_smolvm,
    preflight_platform,
)


def _make_tar_gz(
    path: Path,
    entries: dict[str, bytes],
    *,
    symlinks: dict[str, str] | None = None,
    hardlinks: dict[str, str] | None = None,
) -> tuple[int, str]:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in entries.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
        for name, target in (symlinks or {}).items():
            info = tarfile.TarInfo(name=name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            tar.addfile(info)
        for name, target in (hardlinks or {}).items():
            info = tarfile.TarInfo(name=name)
            info.type = tarfile.LNKTYPE
            info.linkname = target
            tar.addfile(info)
    payload = buf.getvalue()
    path.write_bytes(payload)
    return len(payload), hashlib.sha256(payload).hexdigest()


def _make_zip(path: Path, entries: dict[str, bytes]) -> tuple[int, str]:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    payload = buf.getvalue()
    path.write_bytes(payload)
    return len(payload), hashlib.sha256(payload).hexdigest()


@pytest.mark.parametrize(
    ("system", "machine"),
    [("Darwin", "x86_64"), ("Windows", "ARM64"), ("FreeBSD", "x86_64")],
)
def test_preflight_rejects_unsupported_platforms(system: str, machine: str) -> None:
    with pytest.raises(SmolvmUnavailable, match="no prebuilt runtime"):
        preflight_platform(PlatformProbe(system=system, machine=machine))


def test_preflight_accepts_apple_silicon_without_kvm() -> None:
    release = preflight_platform(PlatformProbe(system="Darwin", machine="arm64"))
    assert "darwin-arm64" in release.archive_name


def test_preflight_requires_kvm_on_linux(tmp_path: Path) -> None:
    missing = tmp_path / "kvm"
    with pytest.raises(SmolvmUnavailable, match="not available"):
        preflight_platform(PlatformProbe(system="Linux", machine="x86_64", kvm_device=missing))

    present = tmp_path / "kvm"
    present.write_bytes(b"")
    with pytest.raises(SmolvmUnavailable, match="usermod -aG kvm"):
        preflight_platform(
            PlatformProbe(
                system="Linux",
                machine="x86_64",
                kvm_device=present,
                kvm_access=lambda _p, _m: False,
            )
        )

    release = preflight_platform(
        PlatformProbe(
            system="Linux",
            machine="x86_64",
            kvm_device=present,
            kvm_access=lambda _p, _m: True,
        )
    )
    assert "linux-x86_64" in release.archive_name


def test_ensure_smolvm_prefers_env_override_and_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    override = tmp_path / "custom-smolvm"
    override.write_text("#!/bin/sh\n", encoding="utf-8")
    override.chmod(0o755)
    monkeypatch.setenv("ATLAS_SMOLVM_BIN", str(override))
    mac = PlatformProbe(system="Darwin", machine="arm64")

    found = ensure_smolvm(probe=mac, which=lambda _name: None)
    assert found == override

    monkeypatch.delenv("ATLAS_SMOLVM_BIN")
    on_path = tmp_path / "path-smolvm"
    on_path.write_text("#!/bin/sh\n", encoding="utf-8")
    on_path.chmod(0o755)
    found_path = ensure_smolvm(probe=mac, which=lambda _name: str(on_path))
    assert found_path == on_path


def test_ensure_smolvm_rejects_non_executable_windows_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "README.txt"
    bad.write_text("not an exe", encoding="utf-8")
    bad.chmod(0o755)
    monkeypatch.setenv("ATLAS_SMOLVM_BIN", str(bad))

    with pytest.raises(SmolvmUnavailable, match="not an executable file"):
        ensure_smolvm(probe=PlatformProbe(system="Windows", machine="x86_64"))


def test_ensure_smolvm_extracts_guest_rootfs_absolute_symlinks_and_marks_binaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive_src = tmp_path / "release.tar.gz"
    size, digest = _make_tar_gz(
        archive_src,
        {
            "smolvm-1.41.1-darwin-arm64/smolvm": b"#!/bin/sh\necho ok\n",
            "smolvm-1.41.1-darwin-arm64/smolvm-bin": b"binary",
            "smolvm-1.41.1-darwin-arm64/agent-rootfs/bin/busybox": b"busybox",
            "smolvm-1.41.1-darwin-arm64/agent-rootfs/bin/smolvm": b"decoy",
        },
        symlinks={
            "smolvm-1.41.1-darwin-arm64/agent-rootfs/bin/arch": "/bin/busybox",
            "smolvm-1.41.1-darwin-arm64/agent-rootfs/etc/ssl/cert.pem": "/etc/ssl/certs/ca.pem",
        },
        hardlinks={
            "smolvm-1.41.1-darwin-arm64/agent-rootfs/bin/sh": (
                "smolvm-1.41.1-darwin-arm64/agent-rootfs/bin/busybox"
            )
        },
    )
    pin = PinnedRelease(
        archive_name="smolvm-1.41.1-darwin-arm64.tar.gz",
        url="https://example.invalid/smolvm.tar.gz",
        size=size,
        sha256=digest,
    )
    monkeypatch.setitem(smolvm_runtime.RUNTIMES, ("darwin", "arm64"), pin)
    monkeypatch.delenv("ATLAS_SMOLVM_BIN", raising=False)
    mac = PlatformProbe(system="Darwin", machine="arm64")

    fetches: list[str] = []

    def fake_fetch(url: str, dest: Path) -> None:
        fetches.append(url)
        dest.write_bytes(archive_src.read_bytes())

    messages: list[str] = []
    first = ensure_smolvm(
        say=messages.append,
        fetcher=fake_fetch,
        which=lambda _name: None,
        probe=mac,
    )
    assert first.is_file()
    assert "agent-rootfs" not in first.parts
    assert os.access(first, os.X_OK)
    assert os.access(first.parent / "smolvm-bin", os.X_OK)
    assert (first.parent / "agent-rootfs" / "bin" / "arch").is_symlink()
    assert len(fetches) == 1
    assert any("Downloading smolvm" in m for m in messages)

    second = ensure_smolvm(fetcher=fake_fetch, which=lambda _name: None, probe=mac)
    assert second == first
    assert len(fetches) == 1


def test_ensure_smolvm_rejects_escape_symlink_outside_agent_rootfs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive_src = tmp_path / "escape.tar.gz"
    size, digest = _make_tar_gz(
        archive_src,
        {"smolvm": b"#!/bin/sh\n"},
        symlinks={"evil-link": "/etc/passwd"},
    )
    pin = PinnedRelease(
        archive_name="smolvm-1.41.1-darwin-arm64.tar.gz",
        url="https://example.invalid/smolvm.tar.gz",
        size=size,
        sha256=digest,
    )
    monkeypatch.setitem(smolvm_runtime.RUNTIMES, ("darwin", "arm64"), pin)
    monkeypatch.delenv("ATLAS_SMOLVM_BIN", raising=False)

    def copy_archive(_url: str, dest: Path) -> None:
        dest.write_bytes(archive_src.read_bytes())

    with pytest.raises(SmolvmUnavailable, match="unsafe archive path"):
        ensure_smolvm(
            fetcher=copy_archive,
            which=lambda _name: None,
            probe=PlatformProbe(system="Darwin", machine="arm64"),
        )


def test_ensure_smolvm_rejects_corrupted_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive_src = tmp_path / "release.tar.gz"
    size, _ = _make_tar_gz(archive_src, {"smolvm": b"#!/bin/sh\n"})
    pin = PinnedRelease(
        archive_name="smolvm-1.41.1-darwin-arm64.tar.gz",
        url="https://example.invalid/smolvm.tar.gz",
        size=size,
        sha256="0" * 64,
    )
    monkeypatch.setitem(smolvm_runtime.RUNTIMES, ("darwin", "arm64"), pin)
    monkeypatch.delenv("ATLAS_SMOLVM_BIN", raising=False)

    def copy_archive(_url: str, dest: Path) -> None:
        dest.write_bytes(archive_src.read_bytes())

    with pytest.raises(SmolvmUnavailable, match="SHA-256 verification"):
        ensure_smolvm(
            fetcher=copy_archive,
            which=lambda _name: None,
            probe=PlatformProbe(system="Darwin", machine="arm64"),
        )


def test_ensure_smolvm_rejects_path_traversal_in_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive_src = tmp_path / "evil.zip"
    size, digest = _make_zip(archive_src, {"../escape.exe": b"bad", "smolvm.exe": b"ok"})
    pin = PinnedRelease(
        archive_name="smolvm-1.41.1-windows-x86_64.zip",
        url="https://example.invalid/smolvm.zip",
        size=size,
        sha256=digest,
        executable_name="smolvm.exe",
    )
    monkeypatch.setitem(smolvm_runtime.RUNTIMES, ("windows", "x86_64"), pin)
    monkeypatch.delenv("ATLAS_SMOLVM_BIN", raising=False)

    def copy_archive(_url: str, dest: Path) -> None:
        dest.write_bytes(archive_src.read_bytes())

    with pytest.raises(SmolvmUnavailable, match="unsafe archive path"):
        ensure_smolvm(
            fetcher=copy_archive,
            which=lambda _name: None,
            probe=PlatformProbe(system="Windows", machine="x86_64"),
        )


def test_find_installed_smolvm_returns_none_without_kvm_or_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ATLAS_SMOLVM_BIN", raising=False)
    missing_kvm = tmp_path / "no-kvm"
    found = find_installed_smolvm(
        which=lambda _name: None,
        probe=PlatformProbe(system="Linux", machine="x86_64", kvm_device=missing_kvm),
    )
    assert found is None
