"""The Linux container `infra/verify-linux/verify` runs verify-atlas in: a run's profile stays
off the folder Docker shares with the Mac, where SQLite lost a run's writes, and an idle container
goes."""

import os
import shutil
import stat
import subprocess
from pathlib import Path

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]

FAKE_DOCKER = r"""#!/usr/bin/env bash
here=$(dirname "$0")/..
echo "${*//$'\n'/ }" >> "$here/calls.log"
box=$here/containers
case "$1" in
  info) echo aarch64 ;;
  image) exit 0 ;;
  ps)
    for c in $(ls "$box"); do
      case "$*" in
        *label=atlas-verify-owner=*)
          [[ " $* " == *" label=atlas-verify-owner=$(cat "$box/$c/owner") "* ]] || continue ;;
      esac
      echo "$c"
    done ;;
  container)
    c=${@: -1}
    [ -d "$box/$c" ] && [ ! -f "$box/$c/broken" ] || exit 1
    status=$(cat "$box/$c/status")
    case "$4" in
      *Status*Mounts*) echo "$status $(cat "$box/$c/checkout")" ;;
      *Mounts*) cat "$box/$c/checkout" ;;
      *Running*) [ "$status" = running ] && echo true || echo false ;;
    esac ;;
  exec)
    c=$2
    for a in "$@"; do
      case "$a" in *pgrep*) echo "$(cat "$box/$c/idle") $(cat "$box/$c/limit")"; exit 0 ;; esac
    done
    exit 0 ;;
  rm) rm -rf "${box:?}/${@: -1}" ;;
  run) mkdir -p "$box/${4}"; echo running > "$box/$4/status" ;;
  start) ;;
esac
"""


def checkout(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    (repo / "infra/verify-linux").mkdir(parents=True)
    for each in ("verify", "Dockerfile", "apt-packages.txt", "keeper.sh", "hand-back.sh"):
        shutil.copy(ROOT / "infra/verify-linux" / each, repo / "infra/verify-linux" / each)
    for each in ("desktop/bun.lock", "scripts/install-bun.mjs", "uv.lock"):
        (repo / each).parent.mkdir(parents=True, exist_ok=True)
        (repo / each).write_text("lock\n")
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / "docker").write_text(FAKE_DOCKER)
    (tools / "docker").chmod(stat.S_IRWXU)
    (tmp_path / "containers").mkdir()
    return repo, tools


def container(
    tmp_path: Path,
    name: str,
    checkout: Path,
    *,
    status: str = "running",
    idle: int = 0,
    limit: int = 60,
    broken: bool = False,
    owner: int | None = None,
) -> None:
    box = tmp_path / "containers" / name
    box.mkdir()
    (box / "checkout").write_text(f"{checkout}\n")
    (box / "status").write_text(f"{status}\n")
    (box / "idle").write_text(f"{idle}\n")
    (box / "limit").write_text(f"{limit}\n")
    (box / "owner").write_text(f"{os.getuid() if owner is None else owner}\n")
    if broken:
        (box / "broken").write_text("")


def own_name(repo: Path) -> str:
    digest = subprocess.run(
        ["shasum"], input=str(repo), capture_output=True, text=True, check=True
    ).stdout
    return f"atlas-verify-{digest[:10]}"


def verify(
    repo: Path, tools: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(repo / "infra/verify-linux/verify"), *args],
        capture_output=True,
        text=True,
        timeout=HANG_GUARD,
        env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", **(env or {})},
    )


def calls(tmp_path: Path) -> list[str]:
    log = tmp_path / "calls.log"
    return log.read_text().splitlines() if log.exists() else []


def left(tmp_path: Path) -> set[str]:
    return {each.name for each in (tmp_path / "containers").iterdir()}


def test_a_runs_profile_stays_on_the_containers_own_disk(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)

    ran = verify(repo, tools, "up", "--fixture", "productivity")

    assert ran.returncode == 0, ran.stderr
    started = next(c for c in calls(tmp_path) if c.startswith("run "))
    assert "-v /repo/.verify " in started
    assert f"{repo}/.verify/linux:/repo/.verify " not in started
    assert f"{repo}/.verify/linux:/verify-shared " in started
    driver = next(c for c in calls(tmp_path) if "atlas-verify.mjs up" in c)
    assert "ATLAS_VERIFY_SHARED=/verify-shared" in driver


def test_down_ends_the_run_and_removes_the_container(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)
    name = own_name(repo)
    container(tmp_path, name, repo)

    ran = verify(repo, tools, "down")

    assert ran.returncode == 0, ran.stderr
    assert any("atlas-verify.mjs down" in c for c in calls(tmp_path))
    assert name not in left(tmp_path)


def test_a_command_with_no_container_says_to_start_one_and_starts_nothing(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)

    ran = verify(repo, tools, "doctor")

    assert ran.returncode == 1
    assert "start a run with `up`" in ran.stderr
    assert not any(c.startswith("run ") for c in calls(tmp_path))
    assert verify(repo, tools, "down").returncode == 0


def test_a_bare_verify_prints_how_to_use_it(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)
    container(tmp_path, own_name(repo), repo)

    ran = verify(repo, tools)

    assert ran.returncode == 2
    assert "infra/verify-linux/verify up --fixture productivity" in ran.stderr
    assert "unbound variable" not in ran.stderr


def test_up_removes_the_containers_nobody_uses(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)
    other = tmp_path / "other-worktree"
    other.mkdir()
    container(tmp_path, "atlas-verify-gone", tmp_path / "deleted-worktree")
    container(tmp_path, "atlas-verify-exited", other, status="exited")
    container(tmp_path, "atlas-verify-dead", other, status="dead")
    container(tmp_path, "atlas-verify-idle", other, idle=45, limit=30)
    container(tmp_path, "atlas-verify-busy", other, idle=3, limit=30)
    # Docker Desktop names some mounts by its VM's path to the Mac's folder.
    container(tmp_path, "atlas-verify-vm-path", Path(f"/host_mnt{other}"), idle=3)

    ran = verify(repo, tools, "up", "--fixture", "productivity")

    assert ran.returncode == 0, ran.stderr
    assert left(tmp_path) == {"atlas-verify-busy", "atlas-verify-vm-path", own_name(repo)}
    assert "removed atlas-verify-gone (its checkout is gone)" in ran.stderr
    assert "removed atlas-verify-exited (stopped)" in ran.stderr
    assert "removed atlas-verify-idle (no command for 45 minutes)" in ran.stderr


def test_up_leaves_the_containers_of_another_account_on_this_computer(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)
    # Another account's home can't be looked into, so its checkout reads as gone.
    theirs = tmp_path / "home-of-another/atlas"
    someone_else = os.getuid() + 1
    container(tmp_path, "atlas-verify-theirs", theirs, owner=someone_else)
    container(tmp_path, "atlas-verify-idle", theirs, idle=90, owner=someone_else)
    container(tmp_path, "atlas-verify-mine", tmp_path / "deleted-worktree")

    ran = verify(repo, tools, "up", "--fixture", "productivity")

    assert ran.returncode == 0, ran.stderr
    assert left(tmp_path) == {"atlas-verify-theirs", "atlas-verify-idle", own_name(repo)}
    started = next(c for c in calls(tmp_path) if c.startswith("run "))
    assert f"--label atlas-verify-owner={os.getuid()} " in started


def test_prune_keeps_a_container_another_up_just_created_and_one_it_cannot_read(
    tmp_path: Path,
) -> None:
    repo, tools = checkout(tmp_path)
    other = tmp_path / "other-worktree"
    other.mkdir()
    container(tmp_path, "atlas-verify-created", other, status="created")
    container(tmp_path, "atlas-verify-unread", other, status="exited", broken=True)

    ran = verify(repo, tools, "prune")

    assert ran.returncode == 0, ran.stderr
    assert left(tmp_path) == {"atlas-verify-created", "atlas-verify-unread"}


def test_each_container_is_judged_idle_by_its_own_limit(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)
    other = tmp_path / "other-worktree"
    other.mkdir()
    container(tmp_path, "atlas-verify-patient", other, idle=45, limit=60)
    container(tmp_path, "atlas-verify-short", other, idle=10, limit=5)

    ran = verify(repo, tools, "prune", env={"ATLAS_VERIFY_IDLE_MINUTES": "1"})

    assert ran.returncode == 0, ran.stderr
    assert left(tmp_path) == {"atlas-verify-patient"}
    assert "removed atlas-verify-short (no command for 10 minutes)" in ran.stderr


def test_exec_reads_the_run_its_path_names_or_the_one_given(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)
    container(tmp_path, own_name(repo), repo)

    by_path = verify(
        repo, tools, "exec", "sqlite3", ".verify/linux/run-a/home/atlas.db", "select 1"
    )
    given = verify(repo, tools, "exec", "--run", "run-b", "uv", "run", "python", "seed.py")
    latest = verify(repo, tools, "exec", "uv", "run", "python", "seed.py")

    assert by_path.returncode == given.returncode == latest.returncode == 0
    execs = [c for c in calls(tmp_path) if c.startswith("exec ") and "ATLAS_HOME" in c]
    assert "ATLAS_VERIFY_RUN=run-a" in execs[0]
    assert ".verify/run-a/home/atlas.db" in execs[0]
    assert "ATLAS_VERIFY_RUN=run-b" in execs[1]
    assert "--run" not in execs[1]
    assert "ATLAS_VERIFY_RUN=" not in execs[2]


def test_the_container_hands_its_files_in_the_checkout_back_before_it_goes(
    tmp_path: Path,
) -> None:
    repo, tools = checkout(tmp_path)
    owner = f"{os.getuid()}:{os.getgid()}"

    verify(repo, tools, "up", "--fixture", "productivity")
    started = next(c for c in calls(tmp_path) if c.startswith("run "))
    assert f"ATLAS_VERIFY_OWNER={owner}" in started

    verify(repo, tools, "down")
    said = calls(tmp_path)
    hand_back = next(i for i, c in enumerate(said) if "atlas-verify-hand-back" in c)
    removed = max(i for i, c in enumerate(said) if c.startswith("rm -f "))
    assert hand_back < removed


def test_only_up_runs_package_bootstrap_and_other_commands_use_one_exec(tmp_path: Path) -> None:
    repo, tools = checkout(tmp_path)
    container(tmp_path, own_name(repo), repo)

    assert verify(repo, tools, "doctor").returncode == 0
    assert verify(repo, tools, "exec", "true").returncode == 0
    assert verify(repo, tools, "down").returncode == 0

    execs = [c for c in calls(tmp_path) if c.startswith("exec ")]
    assert not any("install-bun.mjs" in c for c in execs)
    doctor_execs = [c for c in execs if "doctor" in c]
    assert len(doctor_execs) == 1
    assert "touch /tmp/atlas-verify-used" in doctor_execs[0]
    cmd_execs = [c for c in execs if "ATLAS_HOME" in c]
    assert len(cmd_execs) == 1
    assert "touch /tmp/atlas-verify-used" in cmd_execs[0]
