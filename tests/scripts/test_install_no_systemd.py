"""Where a login has no systemd user session, scripts/install.sh starts the engine and Atlas's
Chrome itself."""

import os
import shlex
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.scripts.install_harness import (
    Computer,
    alive,
    chrome_service_arguments,
    chrome_unit,
    commit,
    computer,
)
from tests.waits import HANG_GUARD, quiet_for, until


@pytest.fixture
def linux(tmp_path: Path) -> Iterator[Computer]:
    machine = computer(tmp_path)
    machine.env["NO_SYSTEMD"] = "1"
    yield machine
    machine.stop_what_it_started()


def autostart(linux: Computer) -> Path:
    return linux.home / ".config" / "autostart" / "ai.esoteria.atlas.engine.desktop"


def start_command(linux: Computer) -> list[str]:
    return [str(linux.install_dir / "atlas-service"), "start"]


def started(linux: Computer, name: str) -> int:
    [pid] = until(lambda: linux.running(name))
    return pid


def test_with_no_systemd_it_starts_the_engine_and_chrome_itself_and_they_outlive_it(
    linux: Computer,
) -> None:
    installed = linux.install("--from", str(linux.source), "--no-app", "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    steps = [
        line.split("\t")[1] for line in installed.stdout.splitlines() if line.startswith("step")
    ]
    assert steps[-2:] == ["chrome", "service"]
    engine, chrome = started(linux, "engine"), started(linux, "chrome")
    [(_, said)] = linux.served("engine")
    [key] = linux.vault_keys()
    assert said == f"{key} serve --host 127.0.0.1 --port 8700"
    assert shlex.split(linux.served("chrome")[0][1]) == chrome_service_arguments(linux)[1:]
    assert os.getsid(engine) != os.getsid(0) and os.getsid(chrome) != os.getsid(0)
    assert not (linux.home / ".config" / "systemd").exists()
    assert not any(line.startswith("systemctl --user enable") for line in linux.log())


def test_with_no_systemctl_at_all_it_starts_them_itself(linux: Computer) -> None:
    (Path(linux.env["FAKES"]) / "systemctl").unlink()

    installed = linux.install("--from", str(linux.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert started(linux, "engine") and started(linux, "chrome")


def test_a_rerun_restarts_them_and_keeps_the_data(linux: Computer) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    before = started(linux, "engine"), started(linux, "chrome")
    (linux.atlas_home / "atlas.db").write_text("the user's work")
    commit(linux.source, "second")

    updated = linux.install("--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    after = started(linux, "engine"), started(linux, "chrome")
    assert not any(alive(pid) for pid in before)
    assert set(after).isdisjoint(before)
    assert (linux.atlas_home / "atlas.db").read_text() == "the user's work"


def test_uninstall_stops_them_and_removes_what_starts_them_at_login(linux: Computer) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    running = started(linux, "engine"), started(linux, "chrome")
    assert autostart(linux).exists()

    removed = linux.install("--uninstall")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert not any(alive(pid) for pid in running)
    assert not autostart(linux).exists()
    assert not linux.install_dir.exists()
    assert linux.keys.exists()


def test_where_nothing_reaps_a_stopped_process_uninstall_ends_once_only_zombies_are_left(
    linux: Computer,
) -> None:
    finished = linux.install_where_nothing_reaps(
        ["--from", str(linux.source), "--no-app"], ["--uninstall"]
    )

    assert finished.returncode == 0, finished.stdout + finished.stderr
    assert len(linux.served("engine")) == 1 and len(linux.served("chrome")) == 1
    assert not linux.running("engine") and not linux.running("chrome")
    assert not linux.install_dir.exists()


def test_a_desktop_login_starts_them_once_with_the_command_the_next_steps_name(
    linux: Computer,
) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    entry = autostart(linux).read_text().splitlines()
    assert shlex.split(next(line for line in entry if line.startswith("Exec="))[5:]) == (
        start_command(linux)
    )
    started(linux, "engine")
    started(linux, "chrome")
    linux.stop_what_it_started()

    said = [
        subprocess.run(
            start_command(linux),
            env=linux.env,
            check=True,
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
            cwd=linux.home,
        )
        for _ in range(2)
    ]

    assert [(run.stdout, run.stderr) for run in said] == [("", "")] * 2
    started(linux, "engine")
    started(linux, "chrome")
    assert len(linux.served("engine")) == 2 and len(linux.served("chrome")) == 2


def test_a_process_id_left_from_before_a_restart_is_never_taken_for_atlas(
    linux: Computer,
) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    started(linux, "engine")
    started(linux, "chrome")
    linux.stop_what_it_started()
    stranger = subprocess.Popen(["sleep", "600"], start_new_session=True)
    try:
        (linux.install_dir / "run" / "engine.pid").write_text(f"{stranger.pid}\n")

        subprocess.run(start_command(linux), env=linux.env, check=True, timeout=HANG_GUARD)
        engine = started(linux, "engine")
        removed = linux.install("--uninstall")

        assert removed.returncode == 0, removed.stdout + removed.stderr
        assert alive(stranger.pid)
        assert not alive(engine)
    finally:
        stranger.kill()
        stranger.wait()


NOT_YET_IN_ITS_OWN_GROUP = """sleep 0.5
exec {setsid} "$@"
"""
# Linux shows no command line while one program replaces another in a process; this makes it last.
NAMING_NO_SERVICE_YET = """WORDS=$(printf '%s\\n' "$@") exec {setsid} {python} -c '
import os, time
time.sleep(0.5)
words = os.environ.pop("WORDS").splitlines()
os.execvp(words[0], words)'
"""


@pytest.mark.parametrize(
    "at_first",
    [NOT_YET_IN_ITS_OWN_GROUP, NAMING_NO_SERVICE_YET],
    ids=["not-yet-in-its-own-group", "naming-no-service-yet"],
)
def test_a_stop_right_after_a_start_leaves_nothing_running(
    at_first: str, linux: Computer, tmp_path: Path
) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    service = start_command(linux)[0]
    subprocess.run([service, "stop"], env=linux.env, check=True, timeout=HANG_GUARD)
    setsid = tmp_path / "host-tools" / "setsid"
    slow = at_first.format(setsid=setsid.resolve(), python=sys.executable)
    setsid.unlink()
    setsid.write_text("#!/bin/sh\n" + slow)
    setsid.chmod(0o755)

    subprocess.run([service, "start"], env=linux.env, check=True, timeout=HANG_GUARD)
    subprocess.run([service, "stop"], env=linux.env, check=True, timeout=HANG_GUARD)

    assert quiet_for(2, lambda: linux.running("engine") or linux.running("chrome"))


def test_no_browser_stops_atlas_chrome_and_keeps_the_engine(linux: Computer) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    chrome = started(linux, "chrome")

    again = linux.install("--no-app", "--no-browser")

    assert again.returncode == 0, again.stdout + again.stderr
    assert not alive(chrome)
    assert linux.running("chrome") == []
    started(linux, "engine")
    subprocess.run(start_command(linux), env=linux.env, check=True, timeout=HANG_GUARD)
    assert linux.running("chrome") == []


def test_the_next_steps_say_how_to_start_atlas_after_a_restart(linux: Computer) -> None:
    installed = linux.install("--from", str(linux.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (
        "  - Nothing starts Atlas when this computer restarts, as it has no systemd user session."
        f" To start it then, run: {shlex.join(start_command(linux))}"
    ) in installed.stdout.splitlines()
    assert "loginctl enable-linger" not in installed.stdout


def test_on_a_desktop_the_next_steps_say_it_starts_at_login(linux: Computer) -> None:
    linux.env["XDG_CURRENT_DESKTOP"] = "XFCE"

    installed = linux.install("--from", str(linux.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (
        "  - Atlas starts when you log in to this desktop. If it isn't running, start it with:"
        f" {shlex.join(start_command(linux))}"
    ) in installed.stdout.splitlines()


def test_on_wsl_the_next_steps_say_how_to_turn_systemd_on(linux: Computer) -> None:
    linux.env["WSL_DISTRO_NAME"] = "Ubuntu"

    installed = linux.install("--from", str(linux.source), "--no-app", "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (
        "next\tOn WSL, systemd keeps Atlas running: add a [boot] section with systemd=true to"
        " /etc/wsl.conf, run wsl --shutdown in Windows, then run this command again."
    ) in installed.stdout.splitlines()


def test_once_systemd_works_a_rerun_hands_them_to_it(linux: Computer) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    running = started(linux, "engine"), started(linux, "chrome")
    del linux.env["NO_SYSTEMD"]

    again = linux.install("--no-app")

    assert again.returncode == 0, again.stdout + again.stderr
    assert not any(alive(pid) for pid in running)
    assert not autostart(linux).exists()
    assert not (linux.install_dir / "atlas-service").exists()
    assert "systemctl --user restart atlas.service" in linux.log()
    assert chrome_unit(linux).exists()


def test_once_systemd_is_gone_a_rerun_takes_its_services_away(linux: Computer) -> None:
    del linux.env["NO_SYSTEMD"]
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    linux.env["NO_SYSTEMD"] = "1"

    again = linux.install("--no-app")

    assert again.returncode == 0, again.stdout + again.stderr
    assert not (linux.home / ".config" / "systemd" / "user" / "atlas.service").exists()
    assert not chrome_unit(linux).exists()
    assert started(linux, "engine") and started(linux, "chrome")


def test_with_no_setsid_it_says_so_and_installs_nothing(linux: Computer, tmp_path: Path) -> None:
    (tmp_path / "host-tools" / "setsid").unlink()

    installed = linux.install("--from", str(linux.source), "--no-app", "--machine")

    assert installed.returncode == 3, installed.stdout + installed.stderr
    assert "setsid" in installed.stdout.splitlines()[-1]
    assert not linux.install_dir.exists()


def test_a_rerun_whose_chrome_is_gone_stops_atlas_chrome_and_keeps_the_engine(
    linux: Computer,
) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    chrome = started(linux, "chrome")
    (Path(linux.env["FAKES"]) / "google-chrome").unlink()
    linux.env["FAKE_ARCH"] = "aarch64"

    rerun = linux.install("--no-app", "--machine")

    assert rerun.returncode == 10, rerun.stdout + rerun.stderr
    assert not alive(chrome)
    assert not (linux.install_dir / "services" / "chrome").exists()
    assert f"atlas chrome off ATLAS_HOME={linux.atlas_home}" in linux.log()
    started(linux, "engine")


def test_an_engine_that_refuses_to_start_without_its_vault_key_isnt_started_again(
    linux: Computer,
) -> None:
    assert linux.install("--from", str(linux.source), "--no-app").returncode == 0
    subprocess.run([*start_command(linux)[:1], "stop", "engine"], env=linux.env, check=True)
    before = len(linux.served("engine"))

    subprocess.run([*start_command(linux), "engine"], env={**linux.env, "REFUSES": "1"}, check=True)

    until(lambda: len(linux.served("engine")) > before)
    assert quiet_for(5, lambda: len(linux.served("engine")) > before + 1)
