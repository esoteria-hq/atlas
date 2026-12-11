"""scripts/deploy ships only a commit on origin/main, and runs the server's update as its own
systemd unit, so a dropped SSH session can't hang it up before it puts the previous release back.
The server is stood in for by commands on PATH: ssh runs the remote command here, systemd-run runs
the unit's command, and the release's provision script records how it was asked."""

import os
import shutil
import subprocess
from pathlib import Path

from release import ROOT

from tests.waits import HANG_GUARD

FAKES = {
    "uv": 'echo "$FAKE_RELEASE"\necho uv >> "$LOG"\n',
    "scp": 'echo "scp $*" >> "$LOG"\n',
    "ssh": 'echo "ssh $1 $2" >> "$LOG"\nshift 2\nexec bash -c "$1"\n',
    "sudo": '[ "$1" = -v ] && exit 0\nexec "$@"\n',
    "journalctl": "exec sleep 30\n",
    # Everything after systemd-run's own options is the unit's command.
    "systemd-run": (
        'echo "systemd-run $*" >> "$LOG"\nwhile [ "${1#--}" != "$1" ]; do shift; done\nexec "$@"\n'
    ),
    # The release unpacked: its provision script says how it was run, and fails when told to.
    "tar": (
        'while [ "$1" != -C ]; do shift; done\n'
        'mkdir -p "$2/infra/server"\n'
        'printf \'#!/bin/sh\\necho "provision $*" >> "$LOG"\\nexit "${FAIL:-0}"\\n\''
        ' > "$2/infra/server/provision-ec2.sh"\n'
        'chmod +x "$2/infra/server/provision-ec2.sh"\n'
    ),
}


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
        check=True,
        capture_output=True,
    )


def deploying(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """A checkout of a repository whose origin holds main, with the server's commands faked."""
    origin, checkout, fakes = tmp_path / "origin.git", tmp_path / "checkout", tmp_path / "bin"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(checkout)], check=True)
    (checkout / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "deploy", checkout / "scripts" / "deploy")
    git(checkout, "checkout", "-q", "-b", "main")
    git(checkout, "add", "-A")
    git(checkout, "commit", "-qm", "on main")
    git(checkout, "push", "-q", "origin", "main")
    fakes.mkdir()
    for name, body in FAKES.items():
        (fakes / name).write_text("#!/bin/bash\n" + body)
        (fakes / name).chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{fakes}:{os.environ['PATH']}",
        "LOG": str(tmp_path / "log"),
        "FAKE_RELEASE": str(tmp_path / "dist" / "atlas-abc123def456.tar.gz"),
    }
    return checkout, env


def deploy(checkout: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(checkout / "scripts" / "deploy"), "my-atlas-server"],
        env=env,
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
    )


def log(env: dict[str, str]) -> list[str]:
    path = Path(env["LOG"])
    return path.read_text().splitlines() if path.exists() else []


def test_a_commit_on_main_is_installed_by_a_systemd_unit_of_its_own(tmp_path: Path) -> None:
    checkout, env = deploying(tmp_path)

    deployed = deploy(checkout, env)

    assert deployed.returncode == 0, deployed.stderr
    [built, copied, connected, unit, provisioned] = log(env)
    assert (built, copied) == (
        "uv",
        f"scp -q {env['FAKE_RELEASE']} my-atlas-server:/tmp/atlas-abc123def456.tar.gz",
    )
    assert connected.startswith("ssh -t my-atlas-server")
    assert unit.startswith("systemd-run --unit=atlas-deploy-")
    assert "--wait" in unit.split() and "--pipe" not in unit.split()
    assert provisioned == "provision update /tmp/atlas-abc123def456.tar.gz"


def test_an_update_that_fails_on_the_server_fails_the_deploy(tmp_path: Path) -> None:
    checkout, env = deploying(tmp_path)

    deployed = deploy(checkout, {**env, "FAIL": "3"})

    assert deployed.returncode != 0
    assert log(env)[-1] == "provision update /tmp/atlas-abc123def456.tar.gz"


def test_a_commit_not_on_origin_main_is_never_shipped(tmp_path: Path) -> None:
    checkout, env = deploying(tmp_path)
    (checkout / "unmerged.txt").write_text("a branch nobody merged\n")
    git(checkout, "add", "-A")
    git(checkout, "commit", "-qm", "not on main")

    deployed = deploy(checkout, env)

    assert deployed.returncode == 1
    assert "origin/main" in deployed.stderr
    assert log(env) == []
