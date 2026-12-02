"""Provision a bounded Project disk without a runtime root helper or live resizing."""

import grp
import os
import pwd
import shutil
import subprocess
import sys
from pathlib import Path

DATA = Path("/data")
ROOT = DATA / "projects"
PRIVATE = DATA / ".project-storage"
IMAGE = PRIVATE / "volume.img"
READY = PRIVATE / "ready"
CAPACITY = DATA / "project-capacity"


def run(*arguments: str) -> None:
    subprocess.run(arguments, check=True, stdout=subprocess.DEVNULL, timeout=300)


def initialize(capacity: int) -> None:
    if not 64 * 1024**2 <= capacity <= 100 * 1024**3:
        raise ValueError("Project capacity must be from 64 MiB to 100 GiB.")
    if any(path.is_symlink() for path in (PRIVATE, IMAGE, ROOT, CAPACITY)):
        raise ValueError("Project storage ownership cannot be verified.")
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    if PRIVATE.stat().st_uid != 0:
        raise ValueError("The Project disk's private folder must be root-owned.")
    if IMAGE.exists() and IMAGE.stat().st_size != capacity:
        raise ValueError(
            "Capacity changes require explicit offline maintenance; this installer never resizes."
        )
    if os.path.ismount(ROOT):
        if not CAPACITY.exists() or int(CAPACITY.read_text()) != capacity:
            raise ValueError("The mounted Project capacity does not match.")
        profile_data()
        return
    ROOT.mkdir(exist_ok=True)
    if IMAGE.exists() and not READY.exists():
        raise ValueError(
            "An interrupted Project migration needs offline recovery; original files remain."
        )
    if not IMAGE.exists():
        if shutil.disk_usage(DATA).free - capacity < 1024**3:
            raise ValueError("A bounded Project disk requires capacity plus a 1 GiB reserve.")
        run("/usr/bin/fallocate", "-l", str(capacity), str(IMAGE))
        os.chmod(IMAGE, 0o600)
        run(
            "/usr/sbin/mkfs.ext4",
            "-F",
            "-q",
            "-m",
            "0",
            "-E",
            "nodiscard,lazy_itable_init=0,lazy_journal_init=0",
            str(IMAGE),
        )
        staging = PRIVATE / "next"
        staging.mkdir(mode=0o700, exist_ok=True)
        run("/usr/bin/mount", "-o", "loop,nodev,nosuid", str(IMAGE), str(staging))
        try:
            copy_preserving_owners(ROOT, staging)
        finally:
            run("/usr/bin/umount", str(staging))
        READY.write_text(str(capacity))
    if not (PRIVATE / "before-upgrade").exists():
        # Keep any pre-upgrade data as an operator-visible recovery copy; never silently evict it.
        backup = PRIVATE / "before-upgrade"
        ROOT.rename(backup)
        ROOT.mkdir(mode=0o2770)
    elif any(ROOT.iterdir()):
        raise ValueError("Project recovery found two file sets; inspect them before mounting.")
    run("/usr/bin/mount", "-o", "loop,nodev,nosuid", str(IMAGE), str(ROOT))
    terminal = pwd.getpwnam("cc-terminal")
    os.chown(ROOT, terminal.pw_uid, grp.getgrnam("cc-shared").gr_gid)
    os.chmod(ROOT, 0o2770)
    CAPACITY.parent.mkdir(parents=True, exist_ok=True)
    CAPACITY.write_text(str(capacity))
    os.chmod(CAPACITY, 0o644)
    profile_data()


def copy_preserving_owners(source: Path, destination: Path) -> None:
    shutil.copytree(source, destination, dirs_exist_ok=True, symlinks=True)
    for parent, directories, files in os.walk(source, followlinks=False):
        for name in ["", *directories, *files]:
            original = Path(parent) / name
            target = destination / original.relative_to(source)
            owner = original.lstat()
            os.chown(target, owner.st_uid, owner.st_gid, follow_symlinks=False)


def profile_data() -> None:
    # The hard cap includes task environments and downloads, preserving the host reserve.
    profile = ROOT / ".profile"
    profile.mkdir(mode=0o710, exist_ok=True)
    if profile.is_symlink():
        raise ValueError("The bounded data directory cannot be a symbolic link.")
    group = grp.getgrnam("cc-shared").gr_gid
    os.chown(profile, 0, group)
    for name in ("tasks", "work", "downloads", "browser-profile", "browser-use"):
        original, target = DATA / name, profile / name
        if original.is_symlink():
            if original.resolve() != target or target.is_symlink():
                raise ValueError("Unexpected cloud data link; offline inspection is required.")
            continue
        ready = PRIVATE / (name + "-ready")
        backup = PRIVATE / ("before-" + name)
        if not ready.exists():
            if target.exists():
                raise ValueError("Interrupted cloud data migration; original data is preserved.")
            if not original.is_dir():
                raise ValueError("Missing source data; offline inspection is required.")
            copy_preserving_owners(original, target)
            ready.write_text(name)
        if original.exists():
            if backup.exists():
                raise ValueError("Two cloud data backups require offline inspection.")
            original.rename(backup)
        elif not backup.exists():
            raise ValueError("The previous cloud data directory cannot be verified.")
        original.symlink_to(target, target_is_directory=True)


if __name__ == "__main__":
    initialize(int(sys.argv[1]))
