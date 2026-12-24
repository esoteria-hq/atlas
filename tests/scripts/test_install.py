"""scripts/install.sh installs a Self-hosted Atlas from a pasted line: its code, its profile, the
engine's service, the `atlas` command a terminal finds, an update and an uninstall, on a test
computer of stand-ins (install_harness.py) whose services' files are read for what they would
start. Atlas's Chrome's part is test_install_chrome.py, the Vault key's
test_install_vault_key.py."""

import base64
import json
import os
import plistlib
import shlex
import subprocess
import tomllib
from pathlib import Path

import pytest

from atlas.harness import codex_program
from tests.scripts.install_harness import (
    MAC_LABEL,
    Computer,
    a_program,
    commit,
    computer,
    git,
    unit_lines,
)
from tests.waits import HANG_GUARD

SYNC = "uv sync --locked --no-dev --extra claude --no-binary-package claude-agent-sdk --color never"


def test_a_first_install_sets_up_a_self_hosted_profile_and_starts_its_engine(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert installed.stdout.splitlines()[-1] == "done\thttp://127.0.0.1:8700"
    assert all("\t" in line for line in installed.stdout.splitlines()), installed.stdout
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == git(
        linux.source, "rev-parse", "HEAD"
    )
    assert SYNC in linux.log(), (
        "the Agent SDK is built from its source, without the Claude Code its wheel carries"
    )
    assert f"atlas setup --address http://127.0.0.1:8700 ATLAS_HOME={linux.atlas_home}" in (
        linux.log()
    )
    client = json.loads((linux.atlas_home / "client.json").read_text())
    assert client["self_hosted"] is True
    assert "systemctl --user enable atlas.service" in linux.log()
    assert "systemctl --user restart atlas.service" in linux.log()
    assert any("Settings › Language" in line for line in installed.stdout.splitlines())


UV_SAYS = [
    "Downloading cpython-3.12.13-linux-x86_64-gnu (download) (31.0MiB)",
    " Downloaded cpython-3.12.13-linux-x86_64-gnu (download)",
    "Resolved 120 packages in 1ms",
    "Downloading numpy (5.2MiB)",
    "Downloading onnxruntime (29.6MiB)",
    "Downloading tiny (512.0KiB)",
    " Downloaded numpy",
    " Downloaded tiny",
    " Downloaded onnxruntime",
    "Prepared 96 packages in 10.48s",
]
MB_SO_FAR = [
    "progress\tpackages\t32",
    "progress\tpackages\t37",
    "progress\tpackages\t38",
    "progress\tpackages\t69",
]


def _install_while_uv_says(tmp_path: Path, said: str, **env: str) -> tuple[Computer, list[str]]:
    linux = computer(tmp_path)
    (tmp_path / "uv-says").write_text(said)
    linux.env.update(UV_SAYS=str(tmp_path / "uv-says"), **env)
    installed = linux.install("--from", str(linux.source), "--machine")
    assert installed.returncode == 0, installed.stdout + installed.stderr
    lines = installed.stdout.splitlines()
    packages = lines.index(next(line for line in lines if line.startswith("step\tpackages\t")))
    return linux, lines[packages + 1 : packages + 1 + len(MB_SO_FAR)]


def test_the_packages_step_says_how_many_mb_it_has_downloaded_as_each_download_ends(
    tmp_path: Path,
) -> None:
    linux, progress = _install_while_uv_says(tmp_path, "\n".join(UV_SAYS) + "\n")

    assert progress == MB_SO_FAR
    log = (linux.install_dir / "install.log").read_text()
    assert "\n".join(UV_SAYS) in log, "uv's own lines go to install.log, as before"
    assert "uv saw what it said in install.log while it ran" in linux.log(), (
        "each line is handled as uv says it, not once uv ends"
    )


def test_the_mb_count_still_reads_uv_when_the_users_terminal_forces_colour(
    tmp_path: Path,
) -> None:
    linux, progress = _install_while_uv_says(tmp_path, "\n".join(UV_SAYS) + "\n", FORCE_COLOR="1")

    assert progress == MB_SO_FAR
    assert "\x1b[" not in (linux.install_dir / "install.log").read_text()


def test_uvs_last_line_reaches_install_log_without_a_newline(tmp_path: Path) -> None:
    linux, _ = _install_while_uv_says(tmp_path, "\n".join(UV_SAYS))

    assert f"{UV_SAYS[-1]}\n" in (linux.install_dir / "install.log").read_text()


def test_the_locked_agent_sdk_has_a_source_download_to_build_from() -> None:
    # The installer builds claude-agent-sdk from source (--no-binary-package), so a release
    # with wheels only would stop every first install at "couldn't install Atlas's packages".
    lock = tomllib.loads((Path(__file__).parents[2] / "uv.lock").read_text())
    (sdk,) = [each for each in lock["package"] if each["name"] == "claude-agent-sdk"]
    assert "sdist" in sdk, f"claude-agent-sdk {sdk['version']} has no source download in uv.lock"


def test_the_linux_unit_runs_atlas_serve_on_loopback_and_restarts_it(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    assert linux.install("--from", str(linux.source)).returncode == 0

    unit = unit_lines(linux)
    assert shlex.split(unit["ExecStart"][0]) == [
        str(linux.atlas),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        "8700",
    ]
    assert f'"ATLAS_HOME={linux.atlas_home}"' in unit["Environment"]
    assert unit["Restart"] == ["always"]
    assert unit["WantedBy"] == ["default.target"]


def test_the_mac_launch_agent_runs_atlas_serve_at_login_and_keeps_it_alive(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")

    installed = mac.install("--from", str(mac.source), "--no-app", "--port", "8711")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    plist_path = mac.home / "Library" / "LaunchAgents" / "ai.esoteria.atlas.engine.plist"
    agent = plistlib.loads(plist_path.read_bytes())
    assert agent["ProgramArguments"][0] == "/bin/sh"
    assert agent["ProgramArguments"][-6:] == [
        str(mac.atlas),
        "serve",
        "--host",
        "127.0.0.1",
        "--port",
        "8711",
    ]
    assert agent["EnvironmentVariables"]["ATLAS_HOME"] == str(mac.atlas_home)
    assert agent["RunAtLoad"] is True and agent["KeepAlive"] is True
    assert agent["ProcessType"] == "Interactive"
    assert f"launchctl bootstrap gui/{os.getuid()} {plist_path}" in mac.log()
    assert not any(line.startswith("systemctl") for line in mac.log())
    assert not any(line.startswith("launchctl bootout") for line in mac.log())
    assert "Boot-out failed" not in (mac.install_dir / "install.log").read_text(), (
        "a first install boots out no service launchd doesn't have"
    )


def test_running_it_again_updates_the_code_and_keeps_the_data(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--port", "8722").returncode == 0
    (linux.atlas_home / "atlas.db").write_text("the user's work")
    client_before = (linux.atlas_home / "client.json").read_text()
    newer = commit(linux.source, "second")

    updated = linux.install()

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == newer
    assert (linux.atlas_home / "atlas.db").read_text() == "the user's work"
    assert (linux.atlas_home / "client.json").read_text() == client_before
    assert [line for line in linux.log() if line.startswith("atlas setup")] == [
        f"atlas setup --address http://127.0.0.1:8722 ATLAS_HOME={linux.atlas_home}"
    ]
    assert linux.log().count(SYNC) == 2
    assert linux.log().count("systemctl --user restart atlas.service") == 2
    assert shlex.split(unit_lines(linux)["ExecStart"][0])[-1] == "8722"


def test_a_ref_that_is_a_commit_installs_that_commit_whatever_the_branch_moved_to(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    pinned = git(linux.source, "rev-parse", "HEAD")
    commit(linux.source, "second")

    installed = linux.install("--from", str(linux.source), "--ref", pinned)

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == pinned


def test_a_machine_run_with_a_pinned_ref_does_not_pin_a_later_manual_update(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    pinned = git(linux.source, "rev-parse", "HEAD")
    newer = commit(linux.source, "second")

    installed = linux.install("--from", str(linux.source), "--machine", "--no-app", "--ref", pinned)

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == pinned
    assert "ref=\n" in (linux.install_dir / "settings").read_text()

    updated = linux.install("--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert git(linux.install_dir / "code", "rev-parse", "HEAD") == newer


def test_running_it_again_on_a_mac_while_the_engine_runs_starts_it_again(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    assert mac.mac_engine() == "running"

    updated = mac.install("--no-app")

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert mac.mac_engine() == "running"
    assert [line for line in mac.log() if line.endswith(f"{MAC_LABEL}.plist")] == [
        f"launchctl bootstrap gui/{os.getuid()} {mac.home}/Library/LaunchAgents/{MAC_LABEL}.plist"
    ] * 2


def test_a_profile_that_already_exists_is_left_alone(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    kept = {
        "client.json": json.dumps(
            {"server_url": "http://127.0.0.1:8700", "token": "kept-token", "self_hosted": True}
        ),
        "token.sha256": "kept hash\n",
        "atlas.db": "the user's work",
        "keys.env": "ATLAS_VAULT_KEY=" + base64.urlsafe_b64encode(bytes(32)).decode() + "\n",
    }
    for name, body in kept.items():
        (linux.atlas_home / name).write_text(body)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert {name: (linux.atlas_home / name).read_text() for name in kept} == kept
    assert not any(line.startswith("atlas setup") for line in linux.log())


def test_an_update_after_sign_out_finishes_and_says_how_to_sign_back_in(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    signed_out = json.dumps(
        {"server_url": "http://127.0.0.1:8700", "token": "signed-out-token", "self_hosted": True}
    )
    (linux.atlas_home / "client.json").write_text(signed_out)
    (linux.atlas_home / "keys.env").write_text(
        "ATLAS_VAULT_KEY=" + base64.urlsafe_b64encode(bytes(32)).decode() + "\n"
    )

    updated = linux.install("--from", str(linux.source))

    assert updated.returncode == 0, updated.stdout + updated.stderr
    assert "signed out" in updated.stdout and "atlas setup" in updated.stdout, updated.stdout
    assert (linux.atlas_home / "client.json").read_text() == signed_out
    assert not (linux.atlas_home / "token.sha256").exists()


def test_an_engine_refusing_the_apps_token_while_the_profile_has_one_is_not_up(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    a_program(
        linux,
        "sleep",
        '[ "$1" = 1 ] || [ "$1" = 0.15 ] || exec "$(dirname "$FAKES")/host-tools/sleep" "$@"\n',
    )
    linux.atlas_home.mkdir()
    (linux.atlas_home / "client.json").write_text(
        json.dumps(
            {"server_url": "http://127.0.0.1:8700", "token": "a-wrong-token", "self_hosted": True}
        )
    )
    (linux.atlas_home / "token.sha256").write_text("the profile's own token's hash\n")
    (linux.atlas_home / "keys.env").write_text(
        "ATLAS_VAULT_KEY=" + base64.urlsafe_b64encode(bytes(32)).decode() + "\n"
    )

    updated = linux.install("--from", str(linux.source))

    assert updated.returncode == 8, updated.stdout + updated.stderr
    said = updated.stdout + updated.stderr
    assert "didn't answer on 127.0.0.1:8700 within two minutes" in said, said
    assert "signed out" not in said


def test_a_profile_with_a_token_and_no_client_file_keeps_its_token(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    (linux.atlas_home / "token.sha256").write_text("a developer's token\n")

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (linux.atlas_home / "token.sha256").read_text() == "a developer's token\n"
    assert not (linux.atlas_home / "client.json").exists()
    assert "atlas setup --address" in installed.stdout


def test_a_missing_tool_is_named_and_nothing_is_installed(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    tools = tmp_path / "tools-without-git"
    tools.mkdir()
    for folder in (Path("/usr/bin"), Path("/bin")):
        for program in folder.iterdir():
            if program.name != "git" and not (tools / program.name).exists():
                (tools / program.name).symlink_to(program)

    installed = linux.install(
        "--from", str(linux.source), "--machine", path=f"{linux.env['FAKES']}:{tools}"
    )

    assert installed.returncode == 3
    kind, code, words = installed.stdout.splitlines()[-1].split("\t")
    assert (kind, code) == ("failed", "3")
    assert "git" in words and "apt install" in words
    assert not linux.install_dir.exists()
    assert linux.log() == []


def test_packages_that_dont_install_stop_before_the_service(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    assert linux.install("--from", str(linux.source)).returncode == 0
    linux.env["FAIL_UV"] = "1"
    retried = linux.install()

    assert retried.returncode == 7
    assert "packages" in retried.stderr
    assert linux.log().count("systemctl --user restart atlas.service") == 1


def test_uninstall_removes_the_service_and_code_and_keeps_the_data(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0

    removed = linux.install("--uninstall")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert "systemctl --user disable --now atlas.service" in linux.log()
    assert not (linux.home / ".config" / "systemd" / "user" / "atlas.service").exists()
    assert not linux.install_dir.exists()
    assert (linux.atlas_home / "client.json").exists()
    assert linux.keys.exists()
    assert str(linux.atlas_home) in removed.stdout


def test_uninstall_with_remove_data_deletes_the_profile_too(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    removed = mac.install("--uninstall", "--remove-data")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert f"launchctl bootout gui/{os.getuid()}/ai.esoteria.atlas.engine" in mac.log()
    assert not (mac.home / "Library" / "LaunchAgents" / "ai.esoteria.atlas.engine.plist").exists()
    assert not mac.install_dir.exists()
    assert not mac.atlas_home.exists()


def test_remove_data_without_uninstall_is_refused(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    refused = linux.install("--remove-data")

    assert refused.returncode == 2
    assert linux.log() == []


def test_a_first_install_points_the_chatgpt_plan_at_the_codex_the_app_installs(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert "npm" not in installed.stdout
    chatgpt = [line for line in installed.stdout.splitlines() if "ChatGPT plan" in line]
    assert chatgpt == [
        "  - Or your ChatGPT plan: install Codex (curl -fsSL https://chatgpt.com/codex/install.sh"
        f" | sh -s -- --release {codex_program.KNOWN_GOOD}), run codex login, then Settings ›"
        " Language › ChatGPT › Use."
    ]
    assert any(line.startswith("  - Choose a model:") for line in installed.stdout.splitlines())


@pytest.mark.parametrize("machine", [False, True])
def test_a_rerun_on_a_model_that_works_says_so_and_lists_nothing_to_do(
    tmp_path: Path, machine: bool
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    linux.env["RUNS_ON"] = "Atlas already runs on your ChatGPT plan."

    again = linux.install("--from", str(linux.source), *(["--machine"] if machine else []))

    assert again.returncode == 0, again.stdout + again.stderr
    assert f"atlas model ATLAS_HOME={linux.atlas_home}" in linux.log()
    if machine:
        assert "note\tAtlas already runs on your ChatGPT plan." in again.stdout.splitlines()
        assert not any(line.startswith("next\t") for line in again.stdout.splitlines())
        return
    assert again.stdout.endswith(
        "\nAtlas is running on this computer at http://127.0.0.1:8700.\n"
        "Atlas already runs on your ChatGPT plan. There's nothing more to do.\n"
    )
    for first_install_words in ("Next:", "Choose a model", "Codex", "Claude", "Settings"):
        assert first_install_words not in again.stdout


DEBIAN_PROFILE = 'if [ -d "$HOME/.local/bin" ] ; then\n    PATH="$HOME/.local/bin:$PATH"\nfi\n'
PATH_LINE = (
    'case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac'
)


def found_by(machine: Computer, shell: list[str]) -> str:
    found = subprocess.run(
        [*shell, "command -v atlas"],
        env={"HOME": str(machine.home), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
        timeout=HANG_GUARD,
    )
    return found.stdout.strip()


def dotfiles(machine: Computer) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in machine.home.glob(".*") if path.is_file()}


@pytest.mark.parametrize(
    ("os_name", "startup_file"), [("Linux", ".profile"), ("Darwin", ".zprofile")]
)
def test_a_first_install_puts_the_atlas_command_where_a_new_terminal_finds_it(
    tmp_path: Path, os_name: str, startup_file: str
) -> None:
    machine = computer(tmp_path, os_name)

    installed = machine.install("--from", str(machine.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert machine.command.readlink() == machine.atlas
    assert (machine.home / startup_file).read_text().splitlines().count(PATH_LINE) == 1
    sourced = ["sh", "-c", f'. "$HOME/{startup_file}" && eval "$0"']
    assert found_by(machine, sourced) == str(machine.command)
    assert "  - To use the atlas command, open a new terminal." in installed.stdout.splitlines()


def test_a_bash_login_shell_finds_it_when_the_user_has_a_bash_profile(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    (linux.home / ".bash_profile").write_text("# the user's own\n")

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert found_by(linux, ["bash", "-l", "-c"]) == str(linux.command)
    assert not (linux.home / ".profile").exists()


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_running_it_again_leaves_the_command_and_the_startup_file_as_they_were(
    tmp_path: Path, os_name: str
) -> None:
    machine = computer(tmp_path, os_name)
    assert machine.install("--from", str(machine.source), "--no-app").returncode == 0
    before = dotfiles(machine)
    commit(machine.source, "second")

    again = machine.install("--no-app")

    assert again.returncode == 0, again.stdout + again.stderr
    assert machine.command.readlink() == machine.atlas
    assert dotfiles(machine) == before


def test_a_startup_file_that_already_puts_local_bin_on_the_path_is_left_alone(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    (linux.home / ".profile").write_text(DEBIAN_PROFILE)

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert (linux.home / ".profile").read_text() == DEBIAN_PROFILE
    assert found_by(linux, ["bash", "-l", "-c"]) == str(linux.command)


def test_a_shell_it_has_no_startup_file_for_is_told_what_to_do(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env["SHELL"] = "/usr/bin/fish"

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert linux.command.readlink() == linux.atlas
    assert dotfiles(linux) == {}
    assert "Add ~/.local/bin to your PATH to use the atlas command." in installed.stdout
    assert "open a new terminal" not in installed.stdout


def users_own_command(linux: Computer, kind: str) -> Path:
    linux.command.parent.mkdir(parents=True)
    if kind == "program":
        linux.command.write_text("#!/bin/sh\necho the user's own\n")
    else:
        linux.command.symlink_to(linux.home / "elsewhere" / "atlas")
    return linux.command


@pytest.mark.parametrize("kind", ["program", "link elsewhere"])
def test_an_atlas_command_that_isnt_atlass_own_is_never_replaced_or_removed(
    tmp_path: Path, kind: str
) -> None:
    linux = computer(tmp_path)
    theirs = users_own_command(linux, kind)
    before = theirs.read_text() if kind == "program" else theirs.readlink()

    installed = linux.install("--from", str(linux.source))
    removed = linux.install("--uninstall")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert f"Left {theirs}: it isn't Atlas's own." in installed.stdout
    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert (theirs.read_text() if kind == "program" else theirs.readlink()) == before


def test_uninstall_removes_atlass_own_command(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    assert mac.command.readlink() == mac.atlas

    assert mac.install("--uninstall").returncode == 0

    assert not mac.command.is_symlink()


def test_linux_bash_also_updates_existing_bashrc_for_non_login_terminals(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    (linux.home / ".bashrc").write_text("# user bashrc\n")

    installed = linux.install("--from", str(linux.source), "--no-app")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert PATH_LINE in (linux.home / ".bashrc").read_text().splitlines()


def test_uninstall_stops_systemd_units_when_xdg_runtime_dir_is_unset(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source), "--no-app", "--no-browser").returncode == 0

    fakes = Path(linux.env["FAKES"])
    systemctl = fakes / "systemctl"
    body = systemctl.read_text()
    systemctl.write_text(
        "#!/bin/sh\n"
        'echo "systemctl xdg=${XDG_RUNTIME_DIR:-UNSET} $*" >> "$LOG"\n'
        + body.removeprefix("#!/bin/sh\n")
    )
    systemctl.chmod(0o755)
    linux.env.pop("XDG_RUNTIME_DIR", None)
    runtime_dir = linux.system_root / "run" / "user" / str(os.getuid())
    runtime_dir.mkdir(parents=True, exist_ok=True)

    removed = linux.install("--uninstall")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert any(
        "systemctl xdg=" in line
        and "xdg=UNSET" not in line
        and "disable --now atlas.service" in line
        for line in linux.log()
    ), linux.log()
