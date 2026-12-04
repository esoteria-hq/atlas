"""Where Atlas's Chrome can't start because the computer lacks libraries it loads (a bare server or
container), scripts/install.sh still installs Atlas and exits 10 naming what to install: on Debian
and Ubuntu the apt command, with the package names that release uses; elsewhere the libraries
themselves, as `ldd` finds them missing. The test computer is install_harness.py's."""

from pathlib import Path

import pytest

from tests.scripts.install_harness import Computer, a_program, computer

UBUNTU_NOBLE = (
    'PRETTY_NAME="Ubuntu 24.04.3 LTS"\nID=ubuntu\nID_LIKE=debian\n'
    "VERSION_CODENAME=noble\nUBUNTU_CODENAME=noble\n"
)
DEBIAN_BOOKWORM = (
    'PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nID=debian\nVERSION_CODENAME=bookworm\n'
)
MINT_ON_JAMMY = (
    'PRETTY_NAME="Linux Mint 21.3"\nID=linuxmint\nID_LIKE="ubuntu debian"\n'
    "VERSION_CODENAME=virginia\nUBUNTU_CODENAME=jammy\n"
)
FEDORA = 'PRETTY_NAME="Fedora Linux 43"\nID=fedora\n'

WORDS = (
    "Atlas can't browse the web yet: Atlas's Chrome can't start, as this computer lacks libraries"
    " it needs."
)
# What ldd on Chrome for Testing 158 printed in a bare ubuntu:24.04 (2026-12-03), its first three.
MISSING = ("libglib-2.0.so.0", "libnss3.so", "libasound.so.2")
# The packages that held them there and on Debian 12, each list installed and run to a start of
# Chrome for Testing on its own release (2026-12-03).
T64_PACKAGES = (
    "fonts-liberation libasound2t64 libatk-bridge2.0-0t64 libatk1.0-0t64 libatspi2.0-0t64"
    " libcairo2 libcups2t64 libdbus-1-3 libexpat1 libgbm1 libglib2.0-0t64 libgtk-3-0t64 libnspr4"
    " libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3"
    " libxkbcommon0 libxrandr2"
)
OLD_PACKAGES = (
    "fonts-liberation libasound2 libatk-bridge2.0-0 libatk1.0-0 libatspi2.0-0 libcairo2 libcups2"
    " libdbus-1-3 libexpat1 libgbm1 libglib2.0-0 libgtk-3-0 libnspr4 libnss3 libpango-1.0-0"
    " libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2"
)


def bare(tmp_path: Path, os_release: str, sudo: bool = True) -> Computer:
    """A computer with no Chrome installed whose downloaded Chrome for Testing can't load its
    libraries, as on a bare server or in a container."""
    linux = computer(tmp_path)
    linux.os_release.write_text(os_release)
    (Path(linux.env["FAKES"]) / "google-chrome").unlink()
    fetched = linux.install_dir / "chrome" / "158.0.8127.88" / "chrome-linux64" / "chrome"
    fetched.parent.mkdir(parents=True)
    fetched.write_text(
        '#!/bin/bash\necho "$0: error while loading shared libraries: libglib-2.0.so.0: cannot'
        ' open shared object file: No such file or directory" >&2\nexit 127\n'
    )
    fetched.chmod(0o755)
    a_program(
        linux,
        "ldd",
        "echo '\tlinux-vdso.so.1 (0x00007ffd)'\n"
        + "".join(f"echo '\t{library} => not found'\n" for library in MISSING),
    )
    if sudo:
        a_program(linux, "sudo", 'exec "$@"\n')
    else:
        (tmp_path / "host-tools" / "sudo").unlink(missing_ok=True)
    return linux


def failed_line(linux: Computer) -> list[str]:
    installed = linux.install("--from", str(linux.source), "--machine")
    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert "systemctl --user restart atlas.service" in linux.log(), "the engine still runs"
    return installed.stdout.splitlines()[-1].split("\t")


@pytest.mark.parametrize(
    ("os_release", "packages"),
    [(UBUNTU_NOBLE, T64_PACKAGES), (DEBIAN_BOOKWORM, OLD_PACKAGES), (MINT_ON_JAMMY, OLD_PACKAGES)],
    ids=["ubuntu-24.04", "debian-12", "mint-on-ubuntu-22.04"],
)
def test_on_debian_and_ubuntu_it_names_the_apt_packages_that_release_calls_them(
    tmp_path: Path, os_release: str, packages: str
) -> None:
    linux = bare(tmp_path, os_release)

    assert failed_line(linux) == [
        "failed",
        "10",
        f"{WORDS} Install them with this command:",
        f"sudo apt-get update && sudo apt-get install -y {packages}",
    ]


def test_with_no_sudo_it_says_to_run_the_command_as_root(tmp_path: Path) -> None:
    linux = bare(tmp_path, UBUNTU_NOBLE, sudo=False)

    assert failed_line(linux) == [
        "failed",
        "10",
        f"{WORDS} Install them as root with this command:",
        f"apt-get update && apt-get install -y {T64_PACKAGES}",
    ]


def test_elsewhere_it_names_the_missing_libraries_to_look_for(tmp_path: Path) -> None:
    linux = bare(tmp_path, FEDORA)

    assert failed_line(linux) == [
        "failed",
        "10",
        f"{WORDS} Install the packages that have them with your system's package manager:"
        f" {' '.join(MISSING)}",
    ]


def test_in_a_terminal_it_gives_the_command_and_to_run_it_again(tmp_path: Path) -> None:
    linux = bare(tmp_path, UBUNTU_NOBLE)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 10, installed.stdout + installed.stderr
    shown = [line.strip() for line in installed.stdout.splitlines()]
    words = shown.index(f"{WORDS} Install them with this command:")
    assert shown[words + 1 : words + 3] == [
        f"sudo apt-get update && sudo apt-get install -y {T64_PACKAGES}",
        "Then run this again, and Atlas uses it.",
    ]


def test_the_app_is_left_why_and_the_command(tmp_path: Path) -> None:
    linux = bare(tmp_path, UBUNTU_NOBLE)

    failed_line(linux)

    assert (
        "atlas chrome cant-start --why this computer lacks libraries its Chrome needs --fix Install"
        " them with the command Copy command copies, then run Atlas's install command again."
        f" --run sudo apt-get update && sudo apt-get install -y {T64_PACKAGES}"
        f" ATLAS_HOME={linux.atlas_home}"
    ) in linux.log()
