"""The logs of the engine and Atlas's Chrome where scripts/install.sh keeps them (a Mac's
~/Library/Logs/Atlas, and Linux's install folder without systemd) stay within a cap however much
they say: launchd and the installer's own processes never rotate a log, and systemd's journal
needs no help. The test computer is install_harness.py's; its engine and Chrome stand-ins say
LOUD bytes, then their last line."""

import os
import plistlib
import signal
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest

from tests.scripts.install_harness import CHROME_LABEL, MAC_LABEL, Computer, computer
from tests.waits import until

MB = 1024 * 1024
# Each service's log and the old ones it keeps take at most this much.
CAP = 20 * MB
SAID = 50 * MB


def logs_of(folder: Path, name: str) -> list[Path]:
    return sorted(folder.glob(f"{name}.log*"))


def said_it_all(log: Path) -> bool:
    # The writer can move the log aside between a look and a read: not yet, then.
    try:
        return log.read_bytes().endswith(b"its last line\n")
    except FileNotFoundError:
        return False


def assert_capped(folder: Path, name: str) -> None:
    log = folder / f"{name}.log"
    until(lambda: said_it_all(log))
    kept = logs_of(folder, name)
    assert sum(path.stat().st_size for path in kept) <= CAP, [
        (path.name, path.stat().st_size) for path in kept
    ]
    assert folder / f"{name}.log.1" in kept, "it keeps the lines before the newest"


@pytest.fixture
def linux(tmp_path: Path) -> Iterator[Computer]:
    """A Linux computer whose systemctl finds no systemd, so the installer runs Atlas itself."""
    machine = computer(tmp_path)
    machine.env["NO_SYSTEMD"] = "1"
    yield machine
    machine.stop_what_it_started()


def test_without_systemd_each_services_log_stays_within_the_cap(linux: Computer) -> None:
    linux.env["LOUD"] = str(SAID)

    installed = linux.install("--from", str(linux.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert_capped(linux.install_dir / "logs", "engine")
    assert_capped(linux.install_dir / "logs", "chrome")


def test_a_restart_without_systemd_keeps_adding_to_the_log(linux: Computer) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    logs = linux.install_dir / "logs"
    service = str(linux.install_dir / "atlas-service")
    until(lambda: linux.running("engine"))
    (logs / "engine.log").write_text("a line from before the restart\n")
    linux.env["LOUD"] = "1000"

    subprocess.run([service, "stop", "engine"], env=linux.env, check=True)
    subprocess.run([service, "start", "engine"], env=linux.env, check=True)

    until(lambda: said_it_all(logs / "engine.log"))
    assert (logs / "engine.log").read_text().startswith("a line from before the restart\n")


@pytest.mark.parametrize(("label", "name"), [(MAC_LABEL, "engine"), (CHROME_LABEL, "chrome")])
def test_on_a_mac_each_services_log_stays_within_the_cap(
    tmp_path: Path, label: str, name: str
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    agent = plistlib.loads((mac.home / "Library" / "LaunchAgents" / f"{label}.plist").read_bytes())
    logs = mac.home / "Library" / "Logs" / "Atlas"
    assert agent["StandardOutPath"] == agent["StandardErrorPath"] == str(logs / f"{name}.log")

    with open(cast(str, agent["StandardOutPath"]), "ab") as output:
        started = subprocess.Popen(
            cast(list[str], agent["ProgramArguments"]),
            env={
                **cast(dict[str, str], agent["EnvironmentVariables"]),
                **{key: mac.env[key] for key in ("HOME", "LOG", "SERVED")},
                "LOUD": str(SAID),
            },
            cwd=cast(str, agent["WorkingDirectory"]),
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        assert_capped(logs, name)
    finally:
        os.killpg(started.pid, signal.SIGKILL)
        started.wait()
