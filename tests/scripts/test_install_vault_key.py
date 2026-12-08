"""scripts/install.sh's Vault key: made once and never replaced, kept in the login Keychain on a
Mac and in keys.env elsewhere, moved there without ever being lost, and never made for a profile
that holds what an old key sealed; on the installer's test computer (install_harness.py)."""

import base64
import plistlib
import re
import shutil
import stat
import subprocess
from contextlib import closing
from pathlib import Path
from typing import cast

import pytest
from pydantic import SecretStr

from atlas.store import model_keys
from atlas.store.db import connect
from tests.scripts.install_harness import (
    MAC_LABEL,
    PARTS,
    SCRIPT,
    Computer,
    commit,
    computer,
    unit_lines,
)
from tests.waits import HANG_GUARD


def test_a_first_install_makes_the_vault_key_the_linux_engine_is_given(tmp_path: Path) -> None:
    linux = computer(tmp_path)

    assert linux.install("--from", str(linux.source)).returncode == 0

    [key] = linux.vault_keys()
    assert len(base64.urlsafe_b64decode(key)) == 32
    assert stat.S_IMODE(linux.keys.stat().st_mode) == 0o600
    assert unit_lines(linux)["EnvironmentFile"] == [str(linux.keys)]


def launch_agent(mac: Computer) -> dict[str, object]:
    plist = mac.home / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
    return plistlib.loads(plist.read_bytes())


def launched_by_launchd(mac: Computer) -> tuple[subprocess.Popen[bytes], Path]:
    """Starts the launch agent's program as launchd would, with its environment and folder, the
    engine a stand-in that writes down its process id, the Vault key it was given and its
    arguments: the launcher, and the file the engine writes in."""
    said = mac.home / "engine-said"
    mac.atlas.write_text(
        '#!/bin/sh\nprintf "%s\\n%s\\n%s\\n" "$$" "${ATLAS_VAULT_KEY:-}" "$*" > "$SAID"\n'
    )
    agent = launch_agent(mac)
    environment = cast(dict[str, str], agent["EnvironmentVariables"])
    started = subprocess.Popen(
        cast(list[str], agent["ProgramArguments"]),
        env={**environment, "SAID": str(said)},
        cwd=cast(str, agent["WorkingDirectory"]),
        stderr=subprocess.DEVNULL,
    )
    started.wait(timeout=HANG_GUARD)
    return started, said


def start_as_launchd_does(mac: Computer) -> tuple[int, list[str]]:
    """The launcher's process id, and what the engine it became wrote."""
    started, said = launched_by_launchd(mac)
    assert started.returncode == 0
    return started.pid, said.read_text().splitlines()


def test_a_first_install_on_a_mac_keeps_the_vault_key_in_the_login_keychain(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")

    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    key = mac.keychain_key()
    assert key is not None and len(base64.urlsafe_b64decode(key)) == 32
    assert mac.vault_keys() == []
    assert stat.S_IMODE(mac.keys.stat().st_mode) == 0o600
    assert key not in str(launch_agent(mac))
    assert not any(key in line for line in mac.log())
    launcher, (engine, given, arguments) = start_as_launchd_does(mac)
    assert given == key
    # The engine replaces the launcher, so launchd's own process is the engine it stops.
    assert int(engine) == launcher
    assert arguments == "serve --host 127.0.0.1 --port 8700"


def test_a_linux_engine_that_refuses_to_start_without_its_vault_key_isnt_started_again(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert unit_lines(linux)["RestartPreventExitStatus"] == ["78"]


def test_a_mac_with_no_vault_key_to_read_leaves_the_app_why_atlas_wont_start(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    mac.keychain_item.unlink()

    started, said = launched_by_launchd(mac)

    assert started.returncode == 78
    assert not said.exists()
    assert (mac.atlas_home / "engine-cant-start.txt").read_text() == (
        f"The Vault key is missing. There's none in {mac.keys} or the login Keychain"
        " (ai.esoteria.atlas). Unlock the login Keychain, or add the line"
        f" ATLAS_VAULT_KEY=<the profile's key> to {mac.keys}. Atlas then starts again by"
        " itself within 10 seconds.\n"
    )


def test_a_key_file_vault_key_moves_to_the_keychain_once_it_reads_back_the_same(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    mac.atlas_home.mkdir()
    key = base64.urlsafe_b64encode(bytes(range(32))).decode()
    mac.keys.write_text(f"TAVILY_API_KEY=the-users-own\nATLAS_VAULT_KEY={key}\n")

    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    assert mac.keychain_key() == key
    assert mac.keys.read_text() == "TAVILY_API_KEY=the-users-own\n"
    assert stat.S_IMODE(mac.keys.stat().st_mode) == 0o600
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == key


def test_a_key_file_vault_key_stays_when_the_keychain_reads_back_another(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    mac.atlas_home.mkdir()
    key = base64.urlsafe_b64encode(bytes(range(32))).decode()
    kept = f"ATLAS_VAULT_KEY={key}\nTAVILY_API_KEY=the-users-own\n"
    mac.keys.write_text(kept)
    mac.env["READS_BACK_WRONG"] = "1"

    installed = mac.install("--from", str(mac.source), "--no-app")

    assert installed.returncode == 0
    assert "Your login Keychain didn't take your Vault's key" in installed.stdout
    assert mac.keys.read_text() == kept
    del mac.env["READS_BACK_WRONG"]
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == key


def test_a_locked_keychain_leaves_a_new_key_in_the_key_file_until_the_next_install(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    mac.env["LOCKED_KEYCHAIN"] = "1"

    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    [key] = mac.vault_keys()
    assert mac.keychain_key() is None
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == key

    del mac.env["LOCKED_KEYCHAIN"]
    commit(mac.source, "second")
    assert mac.install("--no-app").returncode == 0

    assert (mac.keychain_key(), mac.vault_keys()) == (key, [])


def test_the_engine_doesnt_start_on_a_mac_with_no_vault_key_anywhere(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    mac.keychain_item.unlink()

    started, said = launched_by_launchd(mac)

    assert started.returncode != 0
    assert not said.exists()


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_running_it_again_keeps_the_vault_key_byte_for_byte(tmp_path: Path, os_name: str) -> None:
    machine = computer(tmp_path, os_name)
    assert machine.install("--from", str(machine.source), "--no-app").returncode == 0
    made = machine.keys.read_bytes()
    kept = machine.keychain_key()
    commit(machine.source, "second")

    assert machine.install("--no-app").returncode == 0

    assert machine.keys.read_bytes() == made
    assert machine.keychain_key() == kept
    if os_name == "Darwin":
        _, (_, given, _) = start_as_launchd_does(machine)
        assert given == kept


def test_uninstalling_on_a_mac_keeps_the_keychain_key_unless_the_data_goes_too(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0

    assert mac.install("--uninstall").returncode == 0
    assert mac.keychain_key() is not None

    assert mac.install("--uninstall", "--remove-data").returncode == 0
    assert mac.keychain_key() is None


def test_an_update_that_cant_read_the_keychain_stops_and_leaves_the_vault_key_alone(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    key = mac.keychain_key()
    commit(mac.source, "second")
    mac.env["LOCKED_KEYCHAIN"] = "1"

    updated = mac.install("--no-app")

    assert updated.returncode == 1
    assert "couldn't read your login Keychain" in updated.stderr
    assert (mac.keychain_key(), mac.vault_keys()) == (key, [])
    assert not any(
        line.startswith("launchctl bootout") and MAC_LABEL in line for line in mac.log()
    ), "the update that stopped left the engine running"
    del mac.env["LOCKED_KEYCHAIN"]
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == key


def test_an_update_that_cant_read_the_keychain_keeps_using_the_key_files_key(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    mac.env["LOCKED_KEYCHAIN"] = "1"
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    [key] = mac.vault_keys()
    commit(mac.source, "second")

    updated = mac.install("--no-app")

    assert updated.returncode == 0
    assert "couldn't read your login Keychain" in updated.stdout
    assert (mac.keychain_keys(), mac.vault_keys()) == ({}, [key])
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == key


def test_two_vault_key_lines_in_the_key_file_stay_where_they_are(tmp_path: Path) -> None:
    mac = computer(tmp_path, "Darwin")
    mac.atlas_home.mkdir()
    first = base64.urlsafe_b64encode(bytes(32)).decode()
    last = base64.urlsafe_b64encode(bytes(range(32))).decode()
    kept = f"ATLAS_VAULT_KEY={first}\nATLAS_VAULT_KEY={last}\n"
    mac.keys.write_text(kept)

    installed = mac.install("--from", str(mac.source), "--no-app")

    assert installed.returncode == 0
    assert "more than one Vault key" in installed.stdout
    assert (mac.keys.read_text(), mac.keychain_keys()) == (kept, {})
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == last


def test_an_update_cut_short_before_the_engine_starts_keeps_the_key_in_the_key_file(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    mac.env["LOCKED_KEYCHAIN"] = "1"
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    del mac.env["LOCKED_KEYCHAIN"]
    [key] = mac.vault_keys()
    plist = mac.home / "Library" / "LaunchAgents" / f"{MAC_LABEL}.plist"
    agent = launch_agent(mac)
    arguments = cast(list[str], agent["ProgramArguments"])
    arguments[2] = 'set -a && . "$0" && set +a && exec "$@"'
    plist.write_bytes(plistlib.dumps(agent))
    commit(mac.source, "second")
    mac.env["KILL_INSTALL"] = "1"

    assert mac.install("--no-app").returncode == -9

    assert mac.vault_keys() == [key]
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == key


def test_each_profile_keeps_its_own_keychain_key_and_removing_one_keeps_the_others(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    kept = mac.keychain_key()
    throwaway = tmp_path / "throwaway-profile"
    mac.env["ATLAS_HOME"] = str(throwaway)
    assert mac.install("--from", str(mac.source), "--no-app", "--no-browser").returncode == 0
    [(account, its_own)] = [
        (account, key) for account, key in mac.keychain_keys().items() if key != kept
    ]
    assert account.startswith("ATLAS_VAULT_KEY.")
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == its_own

    assert mac.install("--uninstall", "--remove-data").returncode == 0

    assert not throwaway.exists()
    assert mac.keychain_keys() == {"ATLAS_VAULT_KEY": kept}
    del mac.env["ATLAS_HOME"]
    assert mac.install("--from", str(mac.source), "--no-app", "--no-browser").returncode == 0
    _, (_, given, _) = start_as_launchd_does(mac)
    assert given == kept


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_a_restored_profile_with_sealed_sign_ins_and_no_key_gets_no_new_key(
    tmp_path: Path, os_name: str
) -> None:
    machine = computer(tmp_path, os_name)
    (machine.atlas_home / "credentials").mkdir(parents=True)
    (machine.atlas_home / "credentials" / "gmail.json").write_text(
        '{"v": 1, "sealed": "sealed-with-the-old-key"}'
    )
    (machine.atlas_home / "token.sha256").write_text("kept hash\n")

    restored = machine.install("--from", str(machine.source), "--no-app")

    assert restored.returncode == 1
    assert "so no new key was made. Put your old key back" in restored.stderr
    assert not machine.keys.exists() or machine.vault_keys() == []
    assert machine.keychain_keys() == {}


@pytest.mark.parametrize("os_name", ["Linux", "Darwin"])
def test_a_restored_profile_with_only_vault_entries_and_no_key_gets_no_new_key(
    tmp_path: Path, os_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine = computer(tmp_path, os_name)
    assert machine.install("--from", str(machine.source), "--no-app").returncode == 0
    [old] = list(machine.keychain_keys().values()) or machine.vault_keys()
    monkeypatch.setenv("ATLAS_HOME", str(machine.atlas_home))
    monkeypatch.setenv("ATLAS_VAULT_KEY", old)
    with closing(connect()) as database:
        model_keys.save(
            database, "openai", "gpt-6-luna", SecretStr("sk-a-made-up-key-0123"), now=1.8e9
        )
    shutil.rmtree(machine.keychain, ignore_errors=True)
    machine.keys.write_text("")
    commit(machine.source, "an update")

    restored = machine.install("--no-app")

    assert restored.returncode == 1
    assert (
        f"{machine.atlas_home} holds sign-ins or Vault items sealed with a Vault key this computer"
        " doesn't have, so no new key was made. Put your old key back: add the line"
        f" ATLAS_VAULT_KEY=<your old key> to {machine.keys} and run this again."
    ) in restored.stderr
    assert machine.vault_keys() == []
    assert machine.keychain_keys() == {}


def test_a_profile_whose_database_holds_nothing_sealed_gets_a_new_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    monkeypatch.setenv("ATLAS_HOME", str(linux.atlas_home))
    connect().close()
    linux.keys.write_text("")

    again = linux.install()

    assert again.returncode == 0, again.stdout + again.stderr
    [key] = linux.vault_keys()
    assert len(base64.urlsafe_b64decode(key)) == 32


def test_a_profile_whose_database_cant_be_read_gets_no_new_key(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    (linux.atlas_home / "token.sha256").write_text("kept hash\n")
    (linux.atlas_home / "atlas.db").write_text("not a database")

    installed = linux.install("--from", str(linux.source))

    assert installed.returncode == 1
    assert (
        f"couldn't read {linux.atlas_home}/atlas.db to check what your Vault holds, so no new"
        " Vault key was made."
    ) in installed.stderr
    assert not linux.keys.exists() or linux.vault_keys() == []


def test_the_windows_installer_refuses_a_new_key_with_the_same_check_and_words() -> None:
    """install.ps1's own tests run only on Windows (test_install_ps1.py); this keeps its refusal
    the one tested here."""
    sh = (PARTS / "profile.sh").read_text()
    ps1 = (SCRIPT.parent / "install-windows" / "profile.ps1").read_text()
    sh_check = re.search(r"^VAULT_SEALED_CHECK='(.*)'$", sh, re.M)
    ps1_check = re.search(r"^\$VaultSealedCheck = '(.*)'$", ps1, re.M)

    assert sh_check and ps1_check and sh_check[1] == ps1_check[1]
    words = (
        " holds sign-ins or Vault items sealed with a Vault key this computer doesn't have, so no"
        " new key was made. Put your old key back: add the line ATLAS_VAULT_KEY=<your old key> to"
    )
    assert words in sh and words in ps1


def test_an_existing_profiles_vault_key_is_untouched(tmp_path: Path) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    kept = (
        "TAVILY_API_KEY=the-users-own\nATLAS_VAULT_KEY="
        + base64.urlsafe_b64encode(bytes(range(32))).decode()
        + "\n"
    )
    linux.keys.write_text(kept)
    (linux.atlas_home / "token.sha256").write_text("kept hash\n")

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert linux.keys.read_text() == kept


def test_an_existing_profile_with_no_vault_key_gets_one_and_keeps_its_other_keys(
    tmp_path: Path,
) -> None:
    linux = computer(tmp_path)
    linux.atlas_home.mkdir()
    linux.keys.write_text("TAVILY_API_KEY=the-users-own")

    assert linux.install("--from", str(linux.source)).returncode == 0

    assert linux.keys.read_text().splitlines()[0] == "TAVILY_API_KEY=the-users-own"
    [key] = linux.vault_keys()
    assert len(base64.urlsafe_b64decode(key)) == 32


def test_the_vault_key_it_makes_seals_and_opens_the_users_model_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    linux = computer(tmp_path)
    assert linux.install("--from", str(linux.source)).returncode == 0
    [key] = linux.vault_keys()
    monkeypatch.setenv("ATLAS_VAULT_KEY", key)
    made_up = SecretStr("sk-a-made-up-key-for-the-vault-0123456789")

    with closing(connect()) as database:
        model_keys.save(database, "openai", "gpt-6-luna", made_up, now=1_800_000_000.0)
        opened = model_keys.opened(database)

    assert opened is not None
    assert opened.key.get_secret_value() == made_up.get_secret_value()


def test_locked_keychain_error_names_unlock_command_and_keep_flag_allows_ssh_update(
    tmp_path: Path,
) -> None:
    mac = computer(tmp_path, "Darwin")
    assert mac.install("--from", str(mac.source), "--no-app").returncode == 0
    key = mac.keychain_key()
    commit(mac.source, "second")
    mac.env["LOCKED_KEYCHAIN"] = "1"

    blocked = mac.install("--no-app")
    assert blocked.returncode == 1
    assert "couldn't read your login Keychain" in blocked.stderr
    assert "security unlock-keychain" in blocked.stderr
    assert "--keep-keychain-key" in blocked.stderr

    kept = mac.install("--no-app", "--keep-keychain-key")
    assert kept.returncode == 0
    assert (mac.keychain_key(), mac.vault_keys()) == (key, [])
