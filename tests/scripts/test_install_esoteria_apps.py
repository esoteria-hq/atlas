"""scripts/install.sh keeps the IDs of Esoteria's desktop apps it is given (the signed Mac app
passes them from its build) in the profile's key file, where the engine reads them: each replaces
its own earlier line, nothing else in the file changes, and a name it isn't given stays as it
was."""

import plistlib
import stat
import subprocess
from pathlib import Path
from typing import cast

from tests.scripts.install_harness import MAC_LABEL, Computer, commit, computer, unit_lines
from tests.waits import HANG_GUARD

APPS = {
    "GOOGLE_DESKTOP_CLIENT_ID": "made-up-google-desktop-id.apps.example",
    "GOOGLE_DESKTOP_CLIENT_SECRET": "made-up-google-desktop-secret_0123",
    "MS_DESKTOP_CLIENT_ID": "00000000-made-up0-0000-microsoft000",
    "SLACK_DESKTOP_CLIENT_ID": "1111111111.made-up-slack",
    "LINEAR_DESKTOP_CLIENT_ID": "made-up-linear-desktop-id",
    "ATLAS_GITHUB_DESKTOP_CLIENT_ID": "Ov23-made-up-github",
}


def key_lines(machine: Computer) -> list[str]:
    return machine.keys.read_text().splitlines()


def given(machine: Computer, apps: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Runs the installer again, as the app does after an update, with `apps` in its
    environment."""
    machine.env.update(apps)
    try:
        return machine.install("--no-app")
    finally:
        for name in apps:
            del machine.env[name]


def test_a_first_install_keeps_each_app_id_it_is_given_beside_the_vault_key(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env.update(APPS)

    installed = linux.install("--from", str(linux.source), "--machine")

    assert installed.returncode == 0, installed.stdout + installed.stderr
    lines = key_lines(linux)
    assert [line for line in lines if not line.startswith("ATLAS_VAULT_KEY=")] == [
        f"{name}={value}" for name, value in APPS.items()
    ]
    assert len(linux.vault_keys()) == 1
    assert stat.S_IMODE(linux.keys.stat().st_mode) == 0o600
    assert unit_lines(linux)["EnvironmentFile"] == [str(linux.keys)]
    assert not any(value in installed.stdout + installed.stderr for value in APPS.values())


def test_new_ids_replace_the_old_lines_and_every_other_line_stays_byte_for_byte(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    linux.keys.write_text(
        "TAVILY_API_KEY=the-users-own\n"
        "MS_DESKTOP_CLIENT_ID=an-older-id\n"
        "# the user's own note\n"
        "MS_DESKTOP_CLIENT_ID=an-even-older-id\n"
    )
    linux.keys.chmod(0o600)
    assert linux.install("--from", str(linux.source)).returncode == 0
    before = key_lines(linux)
    commit(linux.source, "second")

    assert given(linux, APPS).returncode == 0

    after = key_lines(linux)
    assert after == [
        "TAVILY_API_KEY=the-users-own",
        f"MS_DESKTOP_CLIENT_ID={APPS['MS_DESKTOP_CLIENT_ID']}",
        "# the user's own note",
        before[-1],
        f"GOOGLE_DESKTOP_CLIENT_ID={APPS['GOOGLE_DESKTOP_CLIENT_ID']}",
        f"GOOGLE_DESKTOP_CLIENT_SECRET={APPS['GOOGLE_DESKTOP_CLIENT_SECRET']}",
        f"SLACK_DESKTOP_CLIENT_ID={APPS['SLACK_DESKTOP_CLIENT_ID']}",
        f"LINEAR_DESKTOP_CLIENT_ID={APPS['LINEAR_DESKTOP_CLIENT_ID']}",
        f"ATLAS_GITHUB_DESKTOP_CLIENT_ID={APPS['ATLAS_GITHUB_DESKTOP_CLIENT_ID']}",
    ]
    assert before[-1].startswith("ATLAS_VAULT_KEY=")
    assert stat.S_IMODE(linux.keys.stat().st_mode) == 0o600


def test_a_name_it_isnt_given_keeps_its_line(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.env.update(APPS)
    assert linux.install("--from", str(linux.source)).returncode == 0
    for name in APPS:
        del linux.env[name]

    assert given(linux, {"MS_DESKTOP_CLIENT_ID": "a-newer-made-up-id"}).returncode == 0

    lines = key_lines(linux)
    assert f"GOOGLE_DESKTOP_CLIENT_ID={APPS['GOOGLE_DESKTOP_CLIENT_ID']}" in lines
    assert f"GOOGLE_DESKTOP_CLIENT_SECRET={APPS['GOOGLE_DESKTOP_CLIENT_SECRET']}" in lines
    assert f"SLACK_DESKTOP_CLIENT_ID={APPS['SLACK_DESKTOP_CLIENT_ID']}" in lines
    assert f"LINEAR_DESKTOP_CLIENT_ID={APPS['LINEAR_DESKTOP_CLIENT_ID']}" in lines
    assert f"ATLAS_GITHUB_DESKTOP_CLIENT_ID={APPS['ATLAS_GITHUB_DESKTOP_CLIENT_ID']}" in lines
    assert [line for line in lines if line.startswith("MS_DESKTOP_CLIENT_ID=")] == [
        "MS_DESKTOP_CLIENT_ID=a-newer-made-up-id"
    ]


def test_given_none_and_given_the_same_ids_again_the_key_file_is_untouched(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env.update(APPS)
    assert linux.install("--from", str(linux.source)).returncode == 0
    made = linux.keys.read_bytes()
    for name in APPS:
        del linux.env[name]

    assert given(linux, {}).returncode == 0
    assert linux.keys.read_bytes() == made
    assert given(linux, APPS).returncode == 0
    assert linux.keys.read_bytes() == made


def test_an_id_a_shell_would_read_as_code_is_left_out_and_the_install_goes_on(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.env.update(APPS)
    linux.env["MS_DESKTOP_CLIENT_ID"] = "$(touch pwned) id"

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert not any(line.startswith("MS_DESKTOP_CLIENT_ID=") for line in key_lines(linux))
    assert f"GOOGLE_DESKTOP_CLIENT_ID={APPS['GOOGLE_DESKTOP_CLIENT_ID']}" in key_lines(linux)


def test_the_mac_engine_starts_with_the_ids_and_its_launch_agent_holds_none(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    mac.env.update(APPS)

    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    said = mac.home / "engine-said"
    names = " ".join(f'"${{{name}:-}}"' for name in APPS)
    mac.atlas.write_text(f'#!/bin/sh\nprintf "%s\\n" {names} > "$SAID"\n')
    plist = mac.home / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
    assert not any(value in plist.read_text() for value in APPS.values())
    agent = plistlib.loads(plist.read_bytes())
    started = subprocess.run(
        cast(list[str], agent["ProgramArguments"]),
        env={**cast(dict[str, str], agent["EnvironmentVariables"]), "SAID": str(said)},
        cwd=cast(str, agent["WorkingDirectory"]),
        timeout=HANG_GUARD,
        check=False,
    )
    assert started.returncode == 0
    assert said.read_text().splitlines() == list(APPS.values())
