"""On-demand smolvm microVM runtime discovery, preflight checks, and SHA-256-pinned downloads.

Atlas downloads official smolvm release archives into `~/.atlas/smolvm/` rather than bundling them
in Python dependencies, because smolvm ships LGPL-2.1/GPL-2.0 guest-kernel components
(`libkrunfw`, `crun`). See `THIRD_PARTY_NOTICES.md`.
"""

import hashlib
import os
import platform
import shutil
import tarfile
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from atlas import file_locks, paths

SMOLVM_VERSION = "1.41.1"
_RELEASE_BASE = f"https://github.com/smol-machines/smolvm/releases/download/v{SMOLVM_VERSION}"
_CHUNK_BYTES = 256 * 1024
_DOWNLOAD_TIMEOUT_S = 180.0
_KVM_DEVICE = Path("/dev/kvm")
_ENV_BIN = "ATLAS_SMOLVM_BIN"
_WINDOWS_EXEC_SUFFIXES = frozenset({".exe", ".cmd", ".bat", ".com"})


@dataclass(frozen=True)
class PinnedRelease:
    """One official smolvm release archive, verified by exact byte length and SHA-256."""

    archive_name: str
    url: str
    size: int
    sha256: str
    executable_name: str = "smolvm"


RUNTIMES: dict[tuple[str, str], PinnedRelease] = {
    ("darwin", "arm64"): PinnedRelease(
        archive_name=f"smolvm-{SMOLVM_VERSION}-darwin-arm64.tar.gz",
        url=f"{_RELEASE_BASE}/smolvm-{SMOLVM_VERSION}-darwin-arm64.tar.gz",
        size=48_084_441,
        sha256="90cbaeef1e89403c3cba8e3219269f9f3709c83990fcea9e0015ab5a106f1060",
    ),
    ("linux", "x86_64"): PinnedRelease(
        archive_name=f"smolvm-{SMOLVM_VERSION}-linux-x86_64.tar.gz",
        url=f"{_RELEASE_BASE}/smolvm-{SMOLVM_VERSION}-linux-x86_64.tar.gz",
        size=59_651_080,
        sha256="2960a9a65ec6e4c4939bd3b8eb3d9e28a39ee7992f9213fab68157ba76ff10c7",
    ),
    ("linux", "arm64"): PinnedRelease(
        archive_name=f"smolvm-{SMOLVM_VERSION}-linux-arm64.tar.gz",
        url=f"{_RELEASE_BASE}/smolvm-{SMOLVM_VERSION}-linux-arm64.tar.gz",
        size=56_992_062,
        sha256="c8e09c7e7879788546b6ba5d86ac82f2fabcde6d270ec49b70d4e154cec23141",
    ),
    ("windows", "x86_64"): PinnedRelease(
        archive_name=f"smolvm-{SMOLVM_VERSION}-windows-x86_64.zip",
        url=f"{_RELEASE_BASE}/smolvm-{SMOLVM_VERSION}-windows-x86_64.zip",
        size=47_804_675,
        sha256="c84c440e1a981836cddc4c0339dcd89f7f4222c0f3b41f4748cec7889a91d2df",
        executable_name="smolvm.exe",
    ),
}

type Fetcher = Callable[[str, Path], None]
type Say = Callable[[str], None]


@dataclass(frozen=True)
class PlatformProbe:
    """Host platform facts used by preflight and discovery (injectable in tests)."""

    system: str | None = None
    machine: str | None = None
    kvm_device: Path = _KVM_DEVICE
    kvm_access: Callable[[Path, int], bool] | None = None


class SmolvmUnavailable(RuntimeError):
    """This computer cannot run smolvm, or the runtime download failed; message is user-facing."""


def _normalize_platform(system: str | None, machine: str | None) -> tuple[str, str]:
    raw_sys = (system or platform.system()).strip().lower()
    raw_arch = (machine or platform.machine()).strip().lower()
    os_name = {"darwin": "darwin", "linux": "linux", "windows": "windows"}.get(raw_sys, raw_sys)
    arch = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "aarch64": "arm64",
        "arm64": "arm64",
    }.get(raw_arch, raw_arch)
    return os_name, arch


def _pinned_release(*, system: str | None = None, machine: str | None = None) -> PinnedRelease:
    """The pinned smolvm archive for this OS/architecture, or SmolvmUnavailable if unsupported."""
    key = _normalize_platform(system, machine)
    release = RUNTIMES.get(key)
    if release is None:
        os_name, arch = key
        raise SmolvmUnavailable(
            f"smolvm has no prebuilt runtime for {os_name}/{arch}. "
            "Use `atlas cloud-computer docker` or Atlas's Chrome (`--this-computer`) instead."
        )
    return release


def preflight_platform(probe: PlatformProbe | None = None) -> PinnedRelease:
    """Check OS/architecture support and Linux `/dev/kvm` access before launching smolvm."""
    host = probe or PlatformProbe()
    release = _pinned_release(system=host.system, machine=host.machine)
    os_name, _ = _normalize_platform(host.system, host.machine)
    if os_name != "linux":
        return release
    if not host.kvm_device.exists():
        raise SmolvmUnavailable(
            f"{host.kvm_device} is not available on this Linux computer (KVM is disabled or nested "
            "virtualization is unavailable). Use `atlas cloud-computer docker` or Atlas's Chrome "
            "instead."
        )
    can_access = host.kvm_access or _default_access
    if not can_access(host.kvm_device, os.R_OK | os.W_OK):
        raise SmolvmUnavailable(
            f"This user cannot read and write {host.kvm_device}. "
            "Add your user to the `kvm` group (`sudo usermod -aG kvm $USER`), log out and back "
            "in, and run this command again."
        )
    return release


def _install_dir() -> Path:
    return paths.smolvm_dir() / "runtime" / f"v{SMOLVM_VERSION}"


def _find_binary_shallow(root: Path, executable_name: str, *, os_name: str) -> Path | None:
    if not root.is_dir():
        return None
    direct = root / executable_name
    if _is_executable(direct, os_name=os_name):
        return direct
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name == "agent-rootfs":
            continue
        candidate = child / executable_name
        if _is_executable(candidate, os_name=os_name):
            return candidate
    return None


def _is_executable(path: Path, *, os_name: str) -> bool:
    if not path.is_file():
        return False
    if os_name == "windows":
        return path.suffix.lower() in _WINDOWS_EXEC_SUFFIXES
    return os.access(path, os.X_OK)


def _default_access(path: Path, mode: int) -> bool:
    return os.access(path, mode)


def _download_http(url: str, destination: Path) -> None:
    try:
        with (
            httpx.Client(follow_redirects=True, timeout=_DOWNLOAD_TIMEOUT_S) as client,
            client.stream("GET", url) as response,
        ):
            response.raise_for_status()
            with destination.open("wb") as handle:
                for chunk in response.iter_bytes(_CHUNK_BYTES):
                    handle.write(chunk)
    except (httpx.HTTPError, OSError) as failed:
        raise SmolvmUnavailable(f"Couldn't download smolvm from {url}: {failed}") from failed


def _verify_archive(archive: Path, release: PinnedRelease) -> None:
    actual_size = archive.stat().st_size
    if actual_size != release.size:
        raise SmolvmUnavailable(
            f"Downloaded {release.archive_name} has size {actual_size}, expected {release.size}."
        )
    digest = hashlib.sha256()
    with archive.open("rb") as handle:
        while chunk := handle.read(_CHUNK_BYTES):
            digest.update(chunk)
    actual_hash = digest.hexdigest()
    if actual_hash != release.sha256:
        raise SmolvmUnavailable(
            f"Downloaded {release.archive_name} failed SHA-256 verification "
            f"(got {actual_hash}, expected {release.sha256})."
        )


def _ensure_within(destination: Path, member_name: str) -> Path:
    resolved_root = destination.resolve()
    target = (resolved_root / member_name).resolve()
    if resolved_root not in (target, *target.parents):
        raise SmolvmUnavailable(f"Refused unsafe archive path: {member_name}")
    return target


def _in_guest_rootfs(member_name: str) -> bool:
    return "agent-rootfs" in Path(member_name).parts


def _extract_tar(archive: Path, destination: Path) -> None:
    try:
        with tarfile.open(archive, "r:*") as tar:
            for member in tar.getmembers():
                _ensure_within(destination, member.name)
                if member.islnk():
                    _ensure_within(destination, member.linkname)
                elif member.issym() and not _in_guest_rootfs(member.name):
                    link_target = Path(member.name).parent / member.linkname
                    _ensure_within(destination, str(link_target))
            tar.extractall(destination, filter="tar")
    except (tarfile.TarError, OSError) as failed:
        raise SmolvmUnavailable(f"Couldn't extract {archive.name}: {failed}") from failed


def _extract_zip(archive: Path, destination: Path) -> None:
    try:
        with zipfile.ZipFile(archive, "r") as zf:
            for info in zf.infolist():
                _ensure_within(destination, info.filename)
            zf.extractall(destination)
    except (zipfile.BadZipFile, OSError) as failed:
        raise SmolvmUnavailable(f"Couldn't extract {archive.name}: {failed}") from failed


def _extract_archive(archive: Path, destination: Path) -> None:
    if archive.name.endswith(".zip"):
        _extract_zip(archive, destination)
    else:
        _extract_tar(archive, destination)


def _mark_executables(staging: Path, executable_name: str, *, os_name: str) -> Path:
    if os_name != "windows":
        for name in (executable_name, "smolvm-bin", "virgl_render_server"):
            for candidate in (staging / name, *(p / name for p in staging.iterdir() if p.is_dir())):
                if candidate.is_file() and candidate.parent.name != "agent-rootfs":
                    candidate.chmod(candidate.stat().st_mode | 0o755)
    found = _find_binary_shallow(staging, executable_name, os_name=os_name)
    if found is None:
        raise SmolvmUnavailable(f"Archive did not contain `{executable_name}` after extraction.")
    return found


def find_installed_smolvm(
    *,
    which: Callable[[str], str | None] = shutil.which,
    probe: PlatformProbe | None = None,
) -> Path | None:
    """Locate an already-installed `smolvm` executable without preflight or network downloads."""
    host = probe or PlatformProbe()
    os_name, arch = _normalize_platform(host.system, host.machine)
    override = os.environ.get(_ENV_BIN, "").strip()
    if override:
        override_path = Path(override)
        return override_path if _is_executable(override_path, os_name=os_name) else None

    release = RUNTIMES.get((os_name, arch))
    if release is not None:
        cached = _find_binary_shallow(_install_dir(), release.executable_name, os_name=os_name)
        if cached is not None:
            return cached

    exe_name = "smolvm.exe" if os_name == "windows" else "smolvm"
    on_path = which(exe_name)
    if on_path:
        return Path(on_path)
    return None


def ensure_smolvm(
    *,
    say: Say | None = None,
    fetcher: Fetcher | None = None,
    which: Callable[[str], str | None] = shutil.which,
    probe: PlatformProbe | None = None,
) -> Path:
    """Locate or download the verified `smolvm` executable after checking platform readiness."""
    host = probe or PlatformProbe()
    os_name, _ = _normalize_platform(host.system, host.machine)
    release = preflight_platform(host)

    override = os.environ.get(_ENV_BIN, "").strip()
    if override:
        override_path = Path(override)
        if not _is_executable(override_path, os_name=os_name):
            raise SmolvmUnavailable(f"{_ENV_BIN}={override} is not an executable file.")
        return override_path

    existing = find_installed_smolvm(which=which, probe=host)
    if existing is not None:
        return existing

    root = paths.smolvm_dir()
    root.mkdir(parents=True, exist_ok=True)
    with file_locks.held(root / "install.lock"):
        cached = _find_binary_shallow(_install_dir(), release.executable_name, os_name=os_name)
        if cached is not None:
            return cached
        return _download_and_extract(
            release, os_name=os_name, say=say, fetcher=fetcher or _download_http
        )


def _download_and_extract(
    release: PinnedRelease, *, os_name: str, say: Say | None, fetcher: Fetcher
) -> Path:
    if say is not None:
        size_mb = release.size / (1024 * 1024)
        say(f"Downloading smolvm v{SMOLVM_VERSION} ({size_mb:.1f} MiB)...")
    target_dir = _install_dir()
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=target_dir.parent, prefix=".smolvm-dl-") as tmp:
            tmp_dir = Path(tmp)
            archive = tmp_dir / release.archive_name
            fetcher(release.url, archive)
            _verify_archive(archive, release)
            staging = tmp_dir / "extracted"
            staging.mkdir()
            _extract_archive(archive, staging)
            _mark_executables(staging, release.executable_name, os_name=os_name)
            if target_dir.exists():
                shutil.rmtree(target_dir)
            shutil.move(str(staging), str(target_dir))
    except OSError as failed:
        raise SmolvmUnavailable(
            f"Couldn't install smolvm v{SMOLVM_VERSION} into {target_dir}: {failed}"
        ) from failed
    installed = _find_binary_shallow(target_dir, release.executable_name, os_name=os_name)
    if installed is None:
        raise SmolvmUnavailable(f"smolvm v{SMOLVM_VERSION} extracted without an executable binary.")
    return installed
