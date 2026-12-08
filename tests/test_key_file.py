"""The profile's key file writes cleanly on Windows too, where os.fchmod does not exist."""

import os
from pathlib import Path

import pytest

from atlas import key_file, paths


def test_replace_succeeds_without_os_fchmod_and_keeps_utf8_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(paths, "key_file", lambda: tmp_path / "keys.env")
    monkeypatch.delattr(os, "fchmod", raising=False)
    (tmp_path / "keys.env").write_text("KEEP=café\nOLD=before\n", encoding="utf-8")

    key_file.replace({"OLD", "NEW"}, {"NEW": "naïve"})

    assert key_file.values({"KEEP", "OLD", "NEW"}) == {"KEEP": "café", "NEW": "naïve"}
    assert (tmp_path / "keys.env").read_text(encoding="utf-8") == "KEEP=café\nNEW=naïve\n"


def test_linux_secret_service_lookup_and_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil
    import subprocess
    import sys

    stored: dict[tuple[str, str], str] = {}

    def fake_run(
        args: list[str],
        *,
        input: str | None = None,
        **_kwargs: object,
    ) -> subprocess.CompletedProcess[str]:
        if args[1] == "store":
            assert input is not None
            stored[(args[4], args[6])] = input
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[1] == "lookup":
            value = stored.get((args[3], args[5]), "")
            if not value:
                raise subprocess.CalledProcessError(1, args)
            return subprocess.CompletedProcess(args, 0, value + "\n", "")
        raise AssertionError(args)

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(paths, "atlas_home", lambda: tmp_path)

    def _which(name: str) -> str | None:
        return "/usr/bin/secret-tool" if name == "secret-tool" else None

    monkeypatch.setattr(shutil, "which", _which)
    monkeypatch.setattr(subprocess, "run", fake_run)

    assert key_file.os_keychain_vault_key() is None
    assert key_file.save_os_keychain_vault_key("vault-secret-linux") == "secret_service"
    assert key_file.os_keychain_vault_key() == ("vault-secret-linux", "secret_service")
    cmd = key_file.vault_backup_command("secret_service")
    assert cmd is not None and cmd.startswith("secret-tool lookup service ai.esoteria.atlas")


def test_windows_credential_manager_lookup_and_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ctypes
    import sys
    from types import SimpleNamespace
    from typing import Any

    saved_blobs: dict[str, bytes] = {}
    freed: list[object] = []

    class FakeAdvapi32:
        def CredWriteW(self, cred_ref: Any, _flags: int) -> int:
            cred = ctypes.cast(cred_ref, ctypes.POINTER(key_file.WindowsCredential)).contents
            saved_blobs[str(cred.TargetName)] = bytes(
                cred.CredentialBlob[: cred.CredentialBlobSize]
            )
            return 1

        def CredReadW(self, target: str, _cred_type: int, _flags: int, out_ref: Any) -> int:
            raw = saved_blobs.get(target)
            if raw is None:
                return 0
            blob = (ctypes.c_ubyte * len(raw))(*raw)
            cred = key_file.WindowsCredential(
                CredentialBlobSize=len(raw),
                CredentialBlob=blob,
                TargetName=target,
            )
            ptr_holder = ctypes.cast(
                out_ref, ctypes.POINTER(ctypes.POINTER(key_file.WindowsCredential))
            )
            ptr_holder[0] = ctypes.pointer(cred)
            freed.append((cred, blob))
            return 1

        def CredFree(self, ptr: object) -> None:
            freed.append(ptr)

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(paths, "atlas_home", lambda: tmp_path)
    monkeypatch.setattr(paths, "key_file", lambda: tmp_path / "keys.env")
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(advapi32=FakeAdvapi32()), raising=False)

    assert key_file.os_keychain_vault_key() is None
    assert key_file.save_os_keychain_vault_key("vault-secret-win") == "credential_manager"
    assert key_file.os_keychain_vault_key() == ("vault-secret-win", "credential_manager")
    win_cmd = key_file.vault_backup_command("key_file", platform="win32")
    assert win_cmd is not None and win_cmd.startswith("Select-String -Path")
