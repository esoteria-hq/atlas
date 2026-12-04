"""On ARM64 Linux, where Chrome for Testing has no build, scripts/install.sh gives Atlas's Chrome
the computer's own Google Chrome or Chromium when one starts, never a snap's; with none it still
installs Atlas, exits 10 and says how to get one on this distribution, a command where one does it.
The test computer is install_harness.py's, on an aarch64 chip."""

import shlex
from pathlib import Path

import pytest

from tests.scripts.install_harness import (
    Computer,
    a_program,
    chrome_service_arguments,
    chrome_unit,
    computer,
    unit_lines,
)

NONE_FOUND = (
    "Atlas can't browse the web yet: it needs Google Chrome or Chromium on this computer and"
    " found none it can use."
)
DEBIAN_COMMAND = "sudo apt update && sudo apt install -y chromium"
GOOGLE_CHROME_ARM64_COMMAND = (
    "cd /tmp && curl -fLO https://dl.google.com/linux/direct/google-chrome-stable_current_arm64.deb"
    " && sudo apt update && sudo apt install -y ./google-chrome-stable_current_arm64.deb"
)
UBUNTU = 'PRETTY_NAME="Ubuntu 24.04.3 LTS"\nID=ubuntu\nID_LIKE=debian\n'


def arm_computer(tmp_path: Path) -> Computer:
    """An aarch64 Linux computer with no Chrome or Chromium on it."""
    arm = computer(tmp_path)
    arm.env["FAKE_ARCH"] = "aarch64"
    (Path(arm.env["FAKES"]) / "google-chrome").unlink()
    return arm


def snap_chromium(arm: Computer) -> None:
    """Ubuntu's chromium-browser: a script that runs the snap."""
    a_program(
        arm,
        "chromium-browser",
        '[ -x /snap/bin/chromium ] || exit 1\nexec /snap/bin/chromium "$@"\n',
    )


def downloaded(arm: Computer) -> list[str]:
    return [line for line in arm.log() if line.startswith("download")]


@pytest.mark.parametrize("name", ["chromium", "chromium-browser", "google-chrome-stable"])
def test_on_arm64_an_installed_chrome_that_starts_is_named_to_the_service(
    tmp_path: Path, name: str
) -> None:
    arm = arm_computer(tmp_path)
    chrome = a_program(arm, name, f'echo "{name} $*" >> "$LOG"\n')

    installed = arm.install("--from", str(arm.source), "--no-app", "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    service = shlex.split(unit_lines(arm, "atlas-chrome.service")["ExecStart"][0])
    assert service == chrome_service_arguments(arm, chrome)
    assert downloaded(arm) == []


def test_on_arm64_debian_with_no_chrome_it_says_to_install_chromium_and_still_runs_atlas(
    tmp_path: Path,
) -> None:
    arm = arm_computer(tmp_path)

    installed = arm.install("--from", str(arm.source), "--no-app", "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == (
        f"failed\t10\t{NONE_FOUND} Install Chromium with this command:\t{DEBIAN_COMMAND}"
    )
    assert "systemctl --user restart atlas.service" in arm.log()
    assert not chrome_unit(arm).exists()
    assert downloaded(arm) == []


@pytest.mark.parametrize("pi_os", ["ID=raspbian\nID_LIKE=debian\n", "ID=debian\n"])
def test_on_raspberry_pi_os_it_says_to_install_chromium(tmp_path: Path, pi_os: str) -> None:
    arm = arm_computer(tmp_path)
    arm.os_release.write_text('PRETTY_NAME="Raspbian GNU/Linux 12 (bookworm)"\n' + pi_os)

    installed = arm.install("--from", str(arm.source), "--no-app", "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1].split("\t")[-1] == DEBIAN_COMMAND


def test_on_arm64_ubuntu_a_snap_chromium_is_refused_and_it_says_to_install_google_chrome(
    tmp_path: Path,
) -> None:
    arm = arm_computer(tmp_path)
    arm.os_release.write_text(UBUNTU)
    snap_chromium(arm)

    installed = arm.install("--from", str(arm.source), "--no-app", "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == (
        f"failed\t10\t{NONE_FOUND} Ubuntu's own Chromium is a snap, which Atlas can't use, so"
        f" install Google Chrome with this command:\t{GOOGLE_CHROME_ARM64_COMMAND}"
    )
    assert not chrome_unit(arm).exists()


def test_on_arm64_ubuntu_in_a_terminal_it_shows_the_words_the_command_and_to_run_it_again(
    tmp_path: Path,
) -> None:
    arm = arm_computer(tmp_path)
    arm.os_release.write_text(UBUNTU)

    installed = arm.install("--from", str(arm.source), "--no-app")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    shown = [line.strip() for line in installed.stdout.splitlines()]
    words = shown.index(
        f"{NONE_FOUND} Ubuntu's own Chromium is a snap, which Atlas can't use, so install Google"
        " Chrome with this command:"
    )
    assert shown[words + 1 : words + 3] == [
        GOOGLE_CHROME_ARM64_COMMAND,
        "Then run this again, and Atlas uses it.",
    ]
    assert "Chrome for Testing has no build" not in installed.stdout


def test_on_arm64_with_no_chrome_atlas_keeps_why_and_the_command_for_the_app(
    tmp_path: Path,
) -> None:
    arm = arm_computer(tmp_path)

    assert arm.install("--from", str(arm.source), "--no-app").returncode == 10

    assert (
        "atlas chrome cant-start --why it found no Chrome or Chromium it can use"
        " --fix Install Chromium with the command Copy command copies, then run Atlas's install"
        f" command again. --run {DEBIAN_COMMAND} ATLAS_HOME={arm.atlas_home}"
    ) in arm.log()


def test_on_another_arm64_distribution_it_says_to_use_its_package_manager(
    tmp_path: Path,
) -> None:
    arm = arm_computer(tmp_path)
    arm.os_release.write_text('PRETTY_NAME="Fedora Linux 43"\nID=fedora\n')

    installed = arm.install("--from", str(arm.source), "--no-app", "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == (
        f"failed\t10\t{NONE_FOUND} Install Google Chrome, or a Chromium that isn't a snap, with"
        " your system's package manager."
    )
    assert "apt" not in installed.stdout
