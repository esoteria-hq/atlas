"""`set-key` runs its smoke check only once a gateway it restarted listens again: a few seconds
after the restart, every check through the gateway would fail."""

import importlib
import io
import socket
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest

from atlas.store import vault
from atlas.store.db import connect
from atlas.vault_entries import ContactDetails

# How long the fake gateway takes to listen again after its restart.
STARTS_AFTER = 0.5


@pytest.fixture
def set_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> ModuleType:
    module = importlib.import_module("infra.server.set_key")
    # A socket's path is short on every platform when relative to where it is.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(module, "GATEWAY_SOCKET", Path("gateway.sock"))
    monkeypatch.setattr(module.os, "geteuid", lambda: 0)
    monkeypatch.setattr(module, "_write", _kept_nowhere)
    monkeypatch.setattr(module.sys, "stdin", io.StringIO("whsec_test\n"))
    return module


def _kept_nowhere(keys: Path, name: str, value: str) -> None:
    """The key file is written nowhere: the test is of when the smoke check runs."""


def gateway_listening_after(delay: float) -> tuple[threading.Thread, list[float]]:
    """A gateway that starts listening at gateway.sock `delay` seconds from now."""
    listening: list[float] = []

    def start() -> None:
        time.sleep(delay)
        server = socket.socket(socket.AF_UNIX)
        server.bind("gateway.sock")
        server.listen()
        listening.append(time.monotonic())
        time.sleep(STARTS_AFTER * 4)
        server.close()

    thread = threading.Thread(target=start)
    thread.start()
    return thread, listening


@pytest.mark.parametrize("name", ["BILLING_STRIPE_WEBHOOK_SECRET", "GOOGLE_OAUTH_CLIENT_SECRET"])
def test_the_smoke_check_waits_until_the_restarted_gateway_listens(
    set_key: ModuleType, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    smoked: list[float] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        if str(set_key.CONFORMANCE) in command:
            smoked.append(time.monotonic())
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(set_key.subprocess, "run", run)
    gateway, listening = gateway_listening_after(STARTS_AFTER)

    with pytest.raises(SystemExit) as exited:
        set_key.main([name])
    gateway.join()

    assert exited.value.code == 0
    [smoke], [listened] = smoked, listening
    assert smoke >= listened


def test_atlass_web_bot_auth_key_goes_to_the_gateway_and_the_machine_broker_alone(
    set_key: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    written: list[Path] = []
    commands: list[list[str]] = []

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0)

    def write(keys: Path, name: str, value: str) -> None:
        written.append(keys)

    def listening(path: Path, wait: float) -> None:
        """The restarted gateway listens at once."""

    monkeypatch.setattr(set_key, "_write", write)
    monkeypatch.setattr(set_key.subprocess, "run", run)
    monkeypatch.setattr(set_key, "_listening", listening)

    with pytest.raises(SystemExit):
        set_key.main(["WEB_BOT_AUTH_KEY"])

    # The gateway signs its key directory with it; the broker hands it to booting machines.
    # No profile reads it.
    assert written == [set_key.GATEWAY_SECRETS]
    assert ["systemctl", "restart", "atlas-gateway", "atlas-builder", "atlas-machines"] in commands
    assert ["profilectl", "restart"] not in commands


OLD_VAULT_KEY = "FakeVaultKey2ForTestsOnlyFakeVaultKey2ForT0="
NEW_VAULT_KEY = "FakeVaultKey3ForTestsOnlyFakeVaultKey3ForT0="


def _profile_with_vault(
    homes: Path, name: str, entries: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A profile whose Vault holds `entries` contacts, sealed under OLD_VAULT_KEY."""
    with monkeypatch.context() as profile:
        profile.setenv("ATLAS_HOME", str(homes / name / ".atlas"))
        profile.setenv("ATLAS_VAULT_KEY", OLD_VAULT_KEY)
        with closing(connect()) as database:
            for n in range(entries):
                vault.save_contact(
                    database,
                    ContactDetails(label=f"Home {n}", addresses=["1 Elm Street"]),
                    now=1.0 + n,
                )


@pytest.fixture
def vault_server(
    set_key: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[list[str], list[list[str]]]:
    """A server whose key file holds the Vault's key: what `set-key` wrote, and ran. The Vaults
    are checked for real, with this checkout's Atlas as the release's."""
    keys = tmp_path / "keys.env"
    keys.write_text(f"ATLAS_VAULT_KEY={OLD_VAULT_KEY}\n")
    monkeypatch.setattr(set_key, "KEYS", keys)
    monkeypatch.setattr(set_key, "PROFILE_HOMES", tmp_path / "profiles")
    written: list[str] = []
    commands: list[list[str]] = []
    really = cast(Callable[..., subprocess.CompletedProcess[str]], subprocess.run)

    def run(command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        if command[:3] == [str(set_key.RELEASE_PYTHON), "-c", set_key._LOCKED]:
            return really(command, **options)
        commands.append(command)
        return subprocess.CompletedProcess(command, 0)

    def write(keys: Path, name: str, value: str) -> None:
        written.append(value)

    monkeypatch.setattr(set_key, "_write", write)
    monkeypatch.setattr(set_key.subprocess, "run", run)
    return written, commands


def _set_vault_key(set_key: ModuleType, monkeypatch: pytest.MonkeyPatch, value: str) -> object:
    monkeypatch.setattr(set_key.sys, "stdin", io.StringIO(value + "\n"))
    with pytest.raises(SystemExit) as exited:
        set_key.main(["ATLAS_VAULT_KEY"])
    return exited.value.code


def test_a_key_that_would_lock_a_vault_is_refused(
    set_key: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, vault_server: Any
) -> None:
    written, commands = vault_server
    _profile_with_vault(tmp_path / "profiles", "dana", 0, monkeypatch)
    _profile_with_vault(tmp_path / "profiles", "sam", 2, monkeypatch)

    refused = str(_set_vault_key(set_key, monkeypatch, NEW_VAULT_KEY))

    assert "sam" in refused and "dana" not in refused
    assert written == [] and commands == []


def test_a_profile_whose_vault_cant_be_read_refuses_a_new_key(
    set_key: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, vault_server: Any
) -> None:
    written, _ = vault_server
    spoiled = tmp_path / "profiles" / "sam" / ".atlas"
    spoiled.mkdir(parents=True)
    (spoiled / "atlas.db").write_bytes(b"not a database")

    assert "sam" in str(_set_vault_key(set_key, monkeypatch, NEW_VAULT_KEY))
    assert written == []


def test_the_key_the_vaults_were_sealed_with_goes_back_after_a_wrong_one(
    set_key: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, vault_server: Any
) -> None:
    written, _ = vault_server
    set_key.KEYS.write_text(f"ATLAS_VAULT_KEY={NEW_VAULT_KEY}\n")
    _profile_with_vault(tmp_path / "profiles", "sam", 2, monkeypatch)

    assert _set_vault_key(set_key, monkeypatch, OLD_VAULT_KEY) == 0
    assert written == [OLD_VAULT_KEY]


@pytest.mark.parametrize("value", [OLD_VAULT_KEY, NEW_VAULT_KEY])
def test_the_vault_key_is_set_again_or_changed_while_no_vault_holds_entries(
    set_key: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    vault_server: Any,
    value: str,
) -> None:
    written, _ = vault_server
    _profile_with_vault(tmp_path / "profiles", "dana", 0, monkeypatch)
    if value == OLD_VAULT_KEY:
        _profile_with_vault(tmp_path / "profiles", "sam", 2, monkeypatch)

    assert _set_vault_key(set_key, monkeypatch, value) == 0
    assert written == [value]
