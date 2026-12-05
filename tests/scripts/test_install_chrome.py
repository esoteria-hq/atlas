"""scripts/install.sh gives a Self-hosted Atlas its own Chrome (Atlas's Chrome, ESO-621): which
Chrome it runs, never a snap and, where AppArmor restricts user namespaces (ESO-652), only one
that starts with its sandbox on; its service; and exit 10 with the words for what to do."""

import os
import plistlib
import shlex
import subprocess
from pathlib import Path

import pytest

from tests.scripts.install_harness import (
    CHROME_FOR_TESTING,
    CHROME_LABEL,
    MAC_LABEL,
    Computer,
    a_program,
    another_program,
    chrome_service_arguments,
    chrome_unit,
    commit,
    computer,
    installed_chrome,
    unit_lines,
)
from tests.waits import HANG_GUARD


def chrome_downloaded(log: list[str]) -> bool:
    """Whether the installer downloaded a Chrome; on Linux it also downloads the Atlas app."""
    return any(line.startswith("download") and "chrome" in line for line in log)


def chrome_launch_agent(mac: Computer) -> Path:
    return mac.home / "Library" / "LaunchAgents" / f"{CHROME_LABEL}.plist"


def mac_chrome_service(mac: Computer) -> list[str]:
    """The service's command the launch agent runs, after the log writer's words before it."""
    program = plistlib.loads(chrome_launch_agent(mac).read_bytes())["ProgramArguments"]
    return program[program.index(str(mac.home / "Library" / "Logs" / "Atlas" / "chrome.log")) + 1 :]


def path_with_no_chrome(computer: Computer, tmp_path: Path) -> str:
    """The stand-ins' PATH with no Chrome or Chromium on it, the host's included."""
    (Path(computer.env["FAKES"]) / "google-chrome").unlink()
    return computer.env["PATH"]


def test_a_fresh_install_starts_atlas_chrome_before_the_engine(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env["DISPLAY"] = ":1"

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert "uv sync --locked --no-dev in cloud_computer" in linux.log()
    assert f"atlas chrome set-up --port 8791 ATLAS_HOME={linux.atlas_home}" in linux.log()
    unit = unit_lines(linux, "atlas-chrome.service")
    assert shlex.split(unit["ExecStart"][0]) == chrome_service_arguments(linux)
    assert unit["Restart"] == ["always"]
    assert unit["Before"] == ["atlas.service"]
    assert unit["WantedBy"] == ["default.target"]
    assert '"DISPLAY=:1"' in unit["Environment"]
    log = linux.log()
    assert "systemctl --user enable atlas-chrome.service" in log
    assert log.index("systemctl --user restart atlas-chrome.service") < log.index(
        "systemctl --user restart atlas.service"
    )
    assert not chrome_downloaded(log)


def test_the_mac_launch_agent_for_atlas_chrome_runs_it_at_login_before_the_engine(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")

    installed = mac.install("--from", str(mac.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    agent = plistlib.loads(chrome_launch_agent(mac).read_bytes())
    assert agent["Label"] == CHROME_LABEL
    assert mac_chrome_service(mac) == chrome_service_arguments(mac)
    assert agent["RunAtLoad"] is True and agent["KeepAlive"] is True
    assert agent["StandardErrorPath"] == str(mac.home / "Library" / "Logs" / "Atlas" / "chrome.log")
    bootstraps = [line for line in mac.log() if line.startswith("launchctl bootstrap")]
    assert bootstraps == [
        f"launchctl bootstrap gui/{os.getuid()} {chrome_launch_agent(mac)}",
        f"launchctl bootstrap gui/{os.getuid()} {mac.home}/Library/LaunchAgents/{MAC_LABEL}.plist",
    ]


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_running_it_again_keeps_atlas_chromes_sign_ins_and_key_and_restarts_it(
    tmp_path: Path, os_name: str
) -> None:
    machine = computer(tmp_path, os_name)
    assert machine.install("--from", str(machine.source), "--no-app").returncode == 0
    cookies = machine.atlas_home / "atlas-chrome" / "Default" / "Cookies"
    cookies.parent.mkdir(parents=True)
    cookies.write_bytes(b"SQLite format 3\x00 a stand-in for the user's sign-ins")
    key = machine.atlas_home / "credentials" / "atlas-chrome.key"
    key_before, hash_before = key.read_bytes(), (cookies.parents[1] / "key.sha256").read_bytes()
    commit(machine.source, "second")

    updated = machine.install("--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert cookies.read_bytes() == b"SQLite format 3\x00 a stand-in for the user's sign-ins"
    assert key.read_bytes() == key_before
    assert (cookies.parents[1] / "key.sha256").read_bytes() == hash_before
    if os_name == "Linux":
        assert machine.log().count("systemctl --user restart atlas-chrome.service") == 2
    else:
        bootstrap = f"launchctl bootstrap gui/{os.getuid()} {chrome_launch_agent(machine)}"
        assert machine.log().count(bootstrap) == 2
        chrome_job = subprocess.run(
            [f"{machine.env['FAKES']}/launchctl", "print", f"gui/{os.getuid()}/{CHROME_LABEL}"],
            env=machine.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=HANG_GUARD,
        )
        assert chrome_job.stdout.strip() == "state = running"


def test_no_browser_sets_up_none_of_atlas_chrome_and_is_remembered(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--no-browser")
    updated = linux.install()

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert not chrome_unit(linux).exists()
    assert not (linux.atlas_home / "atlas-chrome").exists()
    assert not any(
        "cloud_computer" in line or "chrome set-up" in line or "atlas-chrome" in line
        for line in linux.log()
    )
    assert linux.log().count("systemctl --user restart atlas.service") == 2


def test_no_browser_points_the_engine_at_no_chrome_even_with_no_service_left(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    chrome_unit(linux).unlink()

    updated = linux.install("--no-browser")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert f"atlas chrome off ATLAS_HOME={linux.atlas_home}" in linux.log()


def test_no_browser_whose_atlas_chrome_off_fails_says_so_and_fails(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    linux.env["FAIL_CHROME_OFF"] = "1"

    updated = linux.install("--no-browser", "--machine")

    assert updated.returncode == 1, updated.stdout + updated.stderr
    assert updated.stdout.splitlines()[-1].startswith("failed\t1\t")
    assert "Atlas's Chrome" in updated.stdout.splitlines()[-1]


def test_no_browser_after_a_browser_stops_and_removes_its_service(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0

    updated = linux.install("--no-browser")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert "systemctl --user disable --now atlas-chrome.service" in linux.log()
    assert f"atlas chrome off ATLAS_HOME={linux.atlas_home}" in linux.log()
    assert not chrome_unit(linux).exists()
    assert (linux.atlas_home / "atlas-chrome" / "key.sha256").exists()


def test_uninstall_removes_atlas_chromes_service_and_keeps_its_profile(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0

    removed = linux.install("--uninstall")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert "systemctl --user disable --now atlas-chrome.service" in linux.log()
    assert not chrome_unit(linux).exists()
    assert (linux.atlas_home / "atlas-chrome" / "key.sha256").exists()


def test_uninstall_on_a_mac_with_remove_data_removes_atlas_chrome_and_its_profile(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    removed = mac.install("--uninstall", "--remove-data")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert f"launchctl bootout gui/{os.getuid()}/{CHROME_LABEL}" in mac.log()
    assert not chrome_launch_agent(mac).exists()
    assert not mac.atlas_home.exists()


def test_a_downloaded_chrome_that_isnt_the_pinned_one_fails_with_10_and_keeps_nothing(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install(
        "--from", str(linux.source), "--machine", path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1].split("\t")[:2] == ["failed", "10"]
    assert f"download {CHROME_FOR_TESTING}" in linux.log()
    assert not any(line.startswith("unzip") for line in linux.log())
    assert not (linux.install_dir / "chrome").exists()
    assert not chrome_unit(linux).exists()
    assert not any(line.startswith("atlas chrome set-up") for line in linux.log())
    assert "systemctl --user restart atlas.service" in linux.log()


def test_on_linux_with_no_unzip_chrome_is_still_fetched_and_checked(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    path = path_with_no_chrome(linux, tmp_path)
    (Path(linux.env["FAKES"]) / "unzip").unlink()
    (tmp_path / "host-tools" / "unzip").unlink(missing_ok=True)

    installed = linux.install("--from", str(linux.source), "--machine", path=path)

    assert "needs unzip" not in installed.stdout
    assert f"download {CHROME_FOR_TESTING}" in linux.log()
    assert installed.returncode == 10, installed.stdout + installed.stderr


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_an_installed_chrome_is_named_to_the_service_without_a_download(
    tmp_path: Path, os_name: str
) -> None:
    machine = computer(tmp_path, os_name)

    installed = machine.install("--from", str(machine.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not chrome_downloaded(machine.log())
    assert not (machine.install_dir / "chrome").exists()
    if os_name == "Linux":
        service = shlex.split(unit_lines(machine, "atlas-chrome.service")["ExecStart"][0])
        assert "DISPLAY" not in chrome_unit(machine).read_text()
    else:
        service = mac_chrome_service(machine)
    assert service == chrome_service_arguments(machine)


def test_a_chrome_fetched_and_checked_before_is_used_again_and_named_to_the_service(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    fetched = linux.install_dir / "chrome" / "158.0.8127.88" / "chrome-linux64" / "chrome"
    fetched.parent.mkdir(parents=True)
    fetched.write_text("#!/bin/sh\n")
    fetched.chmod(0o755)

    installed = linux.install(
        "--from", str(linux.source), path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not chrome_downloaded(linux.log())
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service == chrome_service_arguments(linux, fetched)


RESTRICTED_WORDS = (
    "Atlas can't browse the web yet: this computer's security settings (AppArmor) stop the "
    "Chrome Atlas downloads from using its sandbox, and Atlas never browses without one. "
    "Install Google Chrome, which they let use it, with this command:"
)
GOOGLE_CHROME_COMMAND = (
    "cd /tmp && curl -fLO https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb"
    " && sudo apt update && sudo apt install -y ./google-chrome-stable_current_amd64.deb"
)


def test_where_userns_is_restricted_and_no_chrome_is_installed_it_says_how_to_get_one(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["USERNS_RESTRICTED"] = "1"

    installed = linux.install(
        "--from", str(linux.source), "--machine", path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == (
        f"failed\t10\t{RESTRICTED_WORDS}\t{GOOGLE_CHROME_COMMAND}"
    )
    assert not chrome_downloaded(linux.log())
    assert not (linux.install_dir / "chrome").exists()
    assert not chrome_unit(linux).exists()
    assert not any(line.startswith("atlas chrome set-up") for line in linux.log())
    assert "systemctl --user restart atlas.service" in linux.log()


def test_where_userns_is_restricted_atlas_keeps_why_and_the_command_for_the_app(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["USERNS_RESTRICTED"] = "1"

    installed = linux.install(
        "--from", str(linux.source), path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert (
        "atlas chrome cant-start --why AppArmor blocks its Chrome --fix This computer's security"
        " settings (AppArmor) stop the Chrome Atlas downloads from using its sandbox, and Atlas"
        " never browses without one. Install Google Chrome with the command Copy command copies,"
        f" then run Atlas's install command again. --run {GOOGLE_CHROME_COMMAND}"
        f" ATLAS_HOME={linux.atlas_home}"
    ) in linux.log()


def test_in_a_terminal_the_restricted_computer_gets_the_words_the_command_and_to_run_it_again(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["USERNS_RESTRICTED"] = "1"

    installed = linux.install(
        "--from", str(linux.source), path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    shown = [line.strip() for line in installed.stdout.splitlines()]
    assert RESTRICTED_WORDS in shown
    assert shown[shown.index(RESTRICTED_WORDS) + 1] == GOOGLE_CHROME_COMMAND
    assert "Then run this again, and Atlas uses it." in shown


def test_where_userns_is_restricted_an_installed_google_chrome_that_starts_is_used(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["USERNS_RESTRICTED"] = "1"
    google_chrome = a_program(
        linux, "google-chrome-stable", 'echo "google-chrome-stable $*" >> "$LOG"\n'
    )

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    tried = [line for line in linux.log() if line.startswith("google-chrome-stable")]
    assert len(tried) == 1 and "--headless" in tried[0] and "--no-sandbox" not in tried[0]
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service == chrome_service_arguments(linux, google_chrome)
    assert not chrome_downloaded(linux.log())


def test_where_userns_is_restricted_a_chrome_that_cant_start_is_passed_over(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["USERNS_RESTRICTED"] = "1"
    a_program(linux, "google-chrome-stable", "echo 'FATAL: No usable sandbox!' >&2; exit 134\n")

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service == chrome_service_arguments(linux)


@pytest.mark.parametrize("how", ["the snap's own command", "Ubuntu's script that runs the snap"])
def test_ubuntus_snap_chromium_is_never_used(tmp_path: Path, how: str) -> None:
    linux = computer(tmp_path)
    path = path_with_no_chrome(linux, tmp_path)
    if how == "the snap's own command":
        snap = tmp_path / "snapd" / "usr" / "bin" / "snap"
        snap.parent.mkdir(parents=True)
        snap.write_text('#!/bin/sh\necho "snap $*" >> "$LOG"\n')
        snap.chmod(0o755)
        (Path(linux.env["FAKES"]) / "chromium").symlink_to(snap)
    else:
        a_program(
            linux,
            "chromium-browser",
            '[ -x /snap/bin/chromium ] || exit 1\nexec /snap/bin/chromium "$@"\n',
        )

    installed = linux.install("--from", str(linux.source), "--machine", path=path)

    assert f"download {CHROME_FOR_TESTING}" in linux.log()
    assert not chrome_unit(linux).exists() or "chromium" not in chrome_unit(linux).read_text()
    assert installed.returncode == 10, installed.stdout + installed.stderr


def test_where_userns_isnt_restricted_an_installed_chrome_is_still_started_once_first(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    tried = [line for line in linux.log() if line.startswith("google-chrome")]
    assert len(tried) == 1 and "--headless" in tried[0] and "--no-sandbox" not in tried[0]


def a_fetched_chrome(linux: Computer, body: str) -> Path:
    """Chrome for Testing as an earlier install fetched and checked it, running `body`."""
    fetched = linux.install_dir / "chrome" / "158.0.8127.88" / "chrome-linux64" / "chrome"
    fetched.parent.mkdir(parents=True)
    fetched.write_text("#!/bin/bash\n" + body)
    fetched.chmod(0o755)
    return fetched


CANT_START_WORDS = (
    "Atlas can't browse the web yet: Atlas's Chrome can't start on this computer. Chrome said:"
)
MISSING_LIBRARY = (
    "error while loading shared libraries: libnss3.so: cannot open shared object file: "
    "No such file or directory"
)
# A reason of Chrome's own, which the installer passes on as Chrome said it (a missing library has
# words of its own: test_install_chrome_libraries.py).
CHROME_REASON = "Check failed: base::PathExists(locale_file)."
STOPS_ON_IT = (
    f"echo '[7:7:1203/000000.000000:FATAL:resource_bundle.cc(1)] {CHROME_REASON}' >&2\nexit 133\n"
)


def test_a_chrome_that_cant_start_fails_with_10_and_chromes_own_reason(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    a_fetched_chrome(linux, STOPS_ON_IT)

    installed = linux.install(
        "--from", str(linux.source), "--machine", path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == (f"failed\t10\t{CANT_START_WORDS} {CHROME_REASON}")
    assert not chrome_unit(linux).exists()
    assert not any(line.startswith("atlas chrome set-up") for line in linux.log())
    assert "systemctl --user restart atlas.service" in linux.log()


def test_a_chrome_that_cant_start_leaves_chromes_reason_for_the_app(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    a_fetched_chrome(linux, STOPS_ON_IT)

    installed = linux.install(
        "--from", str(linux.source), path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert (
        f"atlas chrome cant-start --why its Chrome can't start. Chrome said: {CHROME_REASON}"
        " --fix Fix what Chrome said, then run Atlas's install command again."
        f" --run  ATLAS_HOME={linux.atlas_home}"
    ) in linux.log()


def test_in_a_terminal_a_chrome_that_cant_start_gets_its_reason_and_to_run_it_again(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    a_fetched_chrome(linux, STOPS_ON_IT)

    installed = linux.install(
        "--from", str(linux.source), path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    shown = [line.strip() for line in installed.stdout.splitlines()]
    assert shown[shown.index(CANT_START_WORDS) + 1] == CHROME_REASON
    assert "Fix that, then run this again." in shown
    assert "Atlas's Chrome runs hidden on this computer" not in installed.stdout


def test_a_passed_over_chromes_reason_is_never_given_for_a_later_failure(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env["FAIL_CHROME_SET_UP"] = "1"
    a_program(linux, "google-chrome-stable", f'echo "$0: {MISSING_LIBRARY}" >&2\nexit 127\n')

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == (
        "failed\t10\tAtlas's Chrome didn't start, so Atlas can't browse the web yet."
    )
    assert "libnss3" not in installed.stdout


def test_on_arm64_linux_an_installed_chrome_that_cant_start_says_why(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env["FAKE_ARCH"] = "aarch64"
    path = path_with_no_chrome(linux, tmp_path)
    a_program(
        linux,
        "chromium",
        "echo '[9:9:1201/000000.000000:FATAL:zygote_host_impl_linux.cc(132)] No usable sandbox!"
        " If you want to live dangerously, you can try using --no-sandbox.' >&2\nexit 134\n",
    )

    installed = linux.install("--from", str(linux.source), "--machine", path=path)

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == (
        f"failed\t10\t{CANT_START_WORDS} No usable sandbox!"
    )
    assert "Install a Chromium" not in installed.stdout
    assert "--no-sandbox" not in installed.stdout
    assert not chrome_unit(linux).exists()


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_a_rerun_whose_chrome_is_gone_stops_and_removes_the_chrome_service(
    tmp_path: Path, os_name: str
) -> None:
    machine = computer(tmp_path, os_name)
    assert machine.install("--from", str(machine.source), "--no-app").returncode == 0
    installed_chrome(machine).unlink()

    rerun = machine.install("--no-app", "--machine")

    assert rerun.returncode == 10, rerun.stdout + rerun.stderr
    log = machine.log()
    off = log.index(f"atlas chrome off ATLAS_HOME={machine.atlas_home}")
    if os_name == "Linux":
        assert "systemctl --user disable --now atlas-chrome.service" in log
        assert not chrome_unit(machine).exists()
        engine_starts = [
            i for i, line in enumerate(log) if line == "systemctl --user restart atlas.service"
        ]
    else:
        assert f"launchctl bootout gui/{os.getuid()}/{CHROME_LABEL}" in log
        assert not chrome_launch_agent(machine).exists()
        agent = machine.home / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
        engine_starts = [
            i
            for i, line in enumerate(log)
            if line == f"launchctl bootstrap gui/{os.getuid()} {agent}"
        ]
    assert off < engine_starts[-1]
    assert (machine.atlas_home / "atlas-chrome" / "key.sha256").exists()
    assert (machine.atlas_home / "credentials" / "atlas-chrome.key").exists()


def test_a_rerun_whose_set_up_fails_keeps_the_service_of_a_chrome_still_there(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    linux.env["FAIL_CHROME_SET_UP"] = "1"

    rerun = linux.install("--machine")

    assert rerun.returncode == 10, rerun.stdout + rerun.stderr
    assert "systemctl --user disable --now atlas-chrome.service" not in linux.log()
    assert not any(line.startswith("atlas chrome off") for line in linux.log())
    assert chrome_unit(linux).exists()


def test_a_rerun_whose_download_fails_keeps_the_service_of_a_chrome_still_there(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    chromium = elsewhere / "chromium"
    chromium.write_text('#!/bin/bash\necho "chromium $*" >> "$LOG"\n')
    chromium.chmod(0o755)
    path = path_with_no_chrome(linux, tmp_path)
    assert linux.install("--from", str(linux.source), path=f"{elsewhere}:{path}").returncode == 0

    rerun = linux.install("--machine", path=path)

    assert rerun.returncode == 10, rerun.stdout + rerun.stderr
    assert f"download {CHROME_FOR_TESTING}" in linux.log()
    assert not any(line.startswith("atlas chrome off") for line in linux.log())
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service == chrome_service_arguments(linux, chromium)


def test_a_rerun_that_set_the_service_up_on_a_chrome_that_starts_keeps_it_when_slow_to_answer(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    path = path_with_no_chrome(linux, tmp_path)
    fetched = a_fetched_chrome(linux, 'echo "chrome $*" >> "$LOG"\n')
    linux.env["FAIL_CHROME_SERVICE"] = "1"

    rerun = linux.install("--machine", path=path)

    assert rerun.returncode == 10, rerun.stdout + rerun.stderr
    assert not any(line.startswith("atlas chrome off") for line in linux.log())
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service == chrome_service_arguments(linux, fetched)


def test_a_fresh_install_whose_chrome_service_fails_to_start_keeps_it_for_systemd_to_retry(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["FAIL_CHROME_SERVICE"] = "1"

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert chrome_unit(linux).exists()
    assert not any(line.startswith("atlas chrome off") for line in linux.log())


def test_a_rerun_once_chrome_is_back_sets_its_service_up_again(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    chrome = Path(linux.env["FAKES"]) / "google-chrome"
    kept = chrome.read_text()
    chrome.unlink()
    assert linux.install().returncode == 10
    a_program(linux, "google-chrome", kept.removeprefix("#!/bin/bash\n"))

    restored = linux.install("--machine")

    assert restored.returncode == 0, restored.stdout + restored.stderr
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service == chrome_service_arguments(linux)
    assert linux.log().count("systemctl --user restart atlas-chrome.service") == 2


def settings(computer: Computer) -> dict[str, str]:
    lines = (computer.install_dir / "settings").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines)


def test_where_another_users_atlas_chrome_holds_8791_this_one_takes_the_next_port(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env["FOREIGN_PORTS"] = "8791 8792"

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert (
        "note\tAnother program on this computer has port 8791, so Atlas's Chrome listens on 8793."
        in installed.stdout
    )
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service[service.index("--port") + 1] == "8793"
    assert f"atlas chrome set-up --port 8793 ATLAS_HOME={linux.atlas_home}" in linux.log()
    assert settings(linux)["chrome_port"] == "8793"


def test_a_rerun_keeps_the_port_its_own_chrome_answers_on(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env["FOREIGN_PORTS"] = "8791"
    assert linux.install("--from", str(linux.source)).returncode == 0
    linux.env["FOREIGN_PORTS"] = ""

    rerun = linux.install("--machine")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service[service.index("--port") + 1] == "8792"
    assert settings(linux)["chrome_port"] == "8792"
    assert "listens on" not in rerun.stdout


def test_a_rerun_whose_port_another_users_chrome_took_since_moves_to_the_next(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    assert settings(linux)["chrome_port"] == "8791"
    linux.env["FOREIGN_PORTS"] = "8791"

    rerun = linux.install("--machine")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert settings(linux)["chrome_port"] == "8792"
    assert f"atlas chrome set-up --port 8792 ATLAS_HOME={linux.atlas_home}" in linux.log()


@pytest.mark.parametrize("kind", ["silent", "banner", "http200"])
def test_a_port_another_program_holds_goes_to_no_atlas_chrome_whatever_it_answers(
    tmp_path: Path, kind: str
) -> None:
    linux = computer(tmp_path)
    with another_program(kind) as held:
        linux.install_dir.mkdir(parents=True)
        (linux.install_dir / "settings").write_text(f"chrome_port={held}\n")
        linux.env["REAL_PORTS"] = str(held)

        installed = linux.install("--from", str(linux.source), "--machine")
        rerun = linux.install("--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (
        f"note\tAnother program on this computer has port {held}, so Atlas's Chrome listens on "
        f"{held + 1}." in installed.stdout
    )
    assert f"atlas chrome set-up --port {held + 1} ATLAS_HOME={linux.atlas_home}" in linux.log()
    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert "listens on" not in rerun.stdout
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service[service.index("--port") + 1] == str(held + 1)
    assert settings(linux)["chrome_port"] == str(held + 1)


def test_a_rerun_whose_port_a_program_answering_every_request_took_since_moves_to_the_next(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    saved = linux.install_dir / "settings"
    with another_program("http200") as held:
        saved.write_text(saved.read_text().replace("chrome_port=8791", f"chrome_port={held}"))
        linux.env["REAL_PORTS"] = str(held)

        rerun = linux.install("--machine")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert (
        f"note\tAnother program on this computer has port {held}, so Atlas's Chrome listens on "
        f"{held + 1}." in rerun.stdout
    )
    assert settings(linux)["chrome_port"] == str(held + 1)


def test_a_program_answering_every_request_on_atlas_chromes_port_is_never_taken_for_it(
    tmp_path: Path,
) -> None:
    """The program takes the port after the installer chose it, before Atlas's Chrome starts."""
    linux = computer(tmp_path)
    a_program(linux, "sleep", '[ "$1" = 1 ] || exec "$(dirname "$FAKES")/host-tools/sleep" "$@"\n')
    key = linux.atlas_home / "credentials" / "atlas-chrome.key"
    with another_program("http200", listens_once=key) as held:
        linux.install_dir.mkdir(parents=True)
        (linux.install_dir / "settings").write_text(f"chrome_port={held}\n")
        linux.env["REAL_PORTS"] = str(held)

        installed = linux.install("--from", str(linux.source), "--machine")

    assert settings(linux)["chrome_port"] == str(held)
    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert (
        "failed\t10\tAtlas's Chrome didn't start, so Atlas can't browse the web yet."
        in installed.stdout
    )


def test_an_engine_given_8791_leaves_it_and_atlas_chrome_takes_the_next_port(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--port", "8791", "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8791"
    assert (
        "note\tAtlas's engine has port 8791, so Atlas's Chrome listens on 8792." in installed.stdout
    )
    service = shlex.split(unit_lines(linux, "atlas-chrome.service")["ExecStart"][0])
    assert service[service.index("--port") + 1] == "8792"
    assert (settings(linux)["port"], settings(linux)["chrome_port"]) == ("8791", "8792")


def test_a_rerun_giving_the_engine_atlas_chromes_port_moves_atlas_chrome_on(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    assert settings(linux)["chrome_port"] == "8791"

    rerun = linux.install("--port", "8791", "--machine")

    assert rerun.returncode == 0, rerun.stdout + rerun.stderr
    assert (settings(linux)["port"], settings(linux)["chrome_port"]) == ("8791", "8792")
    assert f"atlas chrome set-up --port 8792 ATLAS_HOME={linux.atlas_home}" in linux.log()


def test_a_chrome_its_sandbox_stops_gets_the_words_for_google_chrome_though_unrestricted(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    a_fetched_chrome(
        linux,
        "echo '[9:9:1201/000000.000000:FATAL:zygote_host_impl_linux.cc(132)] No usable sandbox!"
        " If you want to live dangerously, you can try using --no-sandbox.' >&2\n"
        "kill -ABRT $$\n",
    )

    installed = linux.install(
        "--from", str(linux.source), "--machine", path=path_with_no_chrome(linux, tmp_path)
    )

    assert installed.returncode == 10, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == (
        f"failed\t10\t{RESTRICTED_WORDS}\t{GOOGLE_CHROME_COMMAND}"
    )
    assert "Aborted" not in installed.stdout + installed.stderr
    assert "--no-sandbox" not in installed.stdout + installed.stderr
    assert not chrome_unit(linux).exists()
