"""The profile's key file, keys.env (`atlas.paths.key_file`): one `NAME=value` per line, which the
installer's service reads into the engine's environment as it starts. The engine reads it as
written, for a key given since it started, and changes it by name: every line of any other name
stays byte for byte, and the file, replaced whole, stays readable by the profile's own user only."""

import ctypes
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from atlas import paths

KEYCHAIN_SERVICE = "ai.esoteria.atlas"
_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2


def _parse_line(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.startswith("export "):
        stripped = stripped[7:].lstrip()
    name, equals, raw = stripped.partition("=")
    if not equals or not name:
        return None
    name = name.strip()
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return name, value


def values(names: Collection[str], path: Path | None = None) -> dict[str, str]:
    """The value of each of `names` the key file (this profile's, or `path`) holds; none when it
    can't be read."""
    try:
        lines = (path or paths.key_file()).read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    found: dict[str, str] = {}
    for line in lines:
        parsed = _parse_line(line)
        if parsed and parsed[0] in names:
            found[parsed[0]] = parsed[1]
    return found


def keychain_account(home: Path | None = None) -> str:
    """The macOS login Keychain account name matching `scripts/install-unix/profile.sh`."""
    resolved = (home or paths.atlas_home()).resolve()
    default = paths.default_atlas_home().resolve()
    if resolved == default:
        return "ATLAS_VAULT_KEY"
    digest = hashlib.sha256(str(resolved).encode()).hexdigest()[:16]
    return f"ATLAS_VAULT_KEY.{digest}"


def macos_keychain_vault_key() -> str | None:
    """Read ATLAS_VAULT_KEY from the macOS login Keychain for this profile, or None off macOS or
    when absent/locked."""
    if sys.platform != "darwin":
        return None
    account = keychain_account()
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"],
            check=True,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=paths.program_environment(),
            timeout=3.0,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None


def _windows_credential_target(account: str | None = None) -> str:
    return f"{KEYCHAIN_SERVICE}:{account or keychain_account()}"


class WindowsCredential(ctypes.Structure):
    _fields_ = [
        ("Flags", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
        ("TargetName", ctypes.c_wchar_p),
        ("Comment", ctypes.c_wchar_p),
        ("LastWritten", ctypes.c_uint64),
        ("CredentialBlobSize", ctypes.c_uint32),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", ctypes.c_uint32),
        ("AttributeCount", ctypes.c_uint32),
        ("Attributes", ctypes.c_void_p),
        ("TargetAlias", ctypes.c_wchar_p),
        ("UserName", ctypes.c_wchar_p),
    ]


_SECRET_TOOL_ENV = (
    "DBUS_SESSION_BUS_ADDRESS",
    "XDG_RUNTIME_DIR",
    "HOME",
    "DISPLAY",
    "WAYLAND_DISPLAY",
)


def _secret_tool_env() -> dict[str, str]:
    env = paths.program_environment()
    for name in _SECRET_TOOL_ENV:
        if value := os.environ.get(name):
            env[name] = value
    return env


def linux_secret_service_vault_key(account: str | None = None) -> str | None:
    """Read ATLAS_VAULT_KEY from the Linux Secret Service (`secret-tool`), or None if absent."""
    if not sys.platform.startswith("linux") or not shutil.which("secret-tool"):
        return None
    target_account = account or keychain_account()
    try:
        out = subprocess.run(
            [
                "secret-tool",
                "lookup",
                "service",
                KEYCHAIN_SERVICE,
                "account",
                target_account,
            ],
            check=True,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=_secret_tool_env(),
            timeout=3.0,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None


def save_linux_secret_service_vault_key(value: str, account: str | None = None) -> bool:
    """Store ATLAS_VAULT_KEY in the Linux Secret Service (`secret-tool`) via stdin."""
    if not sys.platform.startswith("linux") or not shutil.which("secret-tool") or not value.strip():
        return False
    target_account = account or keychain_account()
    try:
        subprocess.run(
            [
                "secret-tool",
                "store",
                "--label=Atlas Vault key",
                "service",
                KEYCHAIN_SERVICE,
                "account",
                target_account,
            ],
            input=value.strip(),
            check=True,
            capture_output=True,
            text=True,
            env=_secret_tool_env(),
            timeout=5.0,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def windows_credential_vault_key(account: str | None = None) -> str | None:
    """Read ATLAS_VAULT_KEY from Windows Credential Manager (advapi32 CredReadW), or None."""
    if sys.platform != "win32":
        return None
    advapi32: Any = getattr(ctypes, "windll", None)
    if advapi32 is None:
        return None
    cred_ptr = ctypes.POINTER(WindowsCredential)()
    target = _windows_credential_target(account)
    try:
        ok = advapi32.advapi32.CredReadW(target, _CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr))
        if not ok or not cred_ptr:
            return None
        cred = cred_ptr.contents
        raw = bytes(cred.CredentialBlob[: cred.CredentialBlobSize])
        try:
            text = raw.decode("utf-16-le") if len(raw) % 2 == 0 and b"\x00" in raw else raw.decode()
        except UnicodeDecodeError:
            return None
        return text.strip() or None
    except OSError:
        return None
    finally:
        if cred_ptr:
            advapi32.advapi32.CredFree(cred_ptr)


def save_windows_credential_vault_key(value: str, account: str | None = None) -> bool:
    """Store ATLAS_VAULT_KEY in Windows Credential Manager (advapi32 CredWriteW)."""
    if sys.platform != "win32" or not value.strip():
        return False
    advapi32: Any = getattr(ctypes, "windll", None)
    if advapi32 is None:
        return False
    encoded = value.strip().encode("utf-8")
    blob = (ctypes.c_ubyte * len(encoded))(*encoded)
    cred = WindowsCredential(
        Flags=0,
        Type=_CRED_TYPE_GENERIC,
        TargetName=_windows_credential_target(account),
        Comment="Atlas Vault key",
        LastWritten=0,
        CredentialBlobSize=len(encoded),
        CredentialBlob=blob,
        Persist=_CRED_PERSIST_LOCAL_MACHINE,
        AttributeCount=0,
        Attributes=None,
        TargetAlias=None,
        UserName=account or keychain_account(),
    )
    try:
        return bool(advapi32.advapi32.CredWriteW(ctypes.byref(cred), 0))
    except OSError:
        return False


def os_keychain_vault_key(*, platform: str | None = None) -> tuple[str, str] | None:
    """Read ATLAS_VAULT_KEY from this OS's secret store; returns `(value, source)` or None."""
    current = sys.platform if platform is None else platform
    if current == "darwin":
        value = macos_keychain_vault_key()
        return (value, "keychain") if value else None
    if current.startswith("linux"):
        value = linux_secret_service_vault_key()
        return (value, "secret_service") if value else None
    if current == "win32":
        value = windows_credential_vault_key()
        return (value, "credential_manager") if value else None
    return None


def save_os_keychain_vault_key(value: str, *, platform: str | None = None) -> str | None:
    """Store ATLAS_VAULT_KEY in this OS's secret store; returns source name or None."""
    current = sys.platform if platform is None else platform
    if current.startswith("linux"):
        return "secret_service" if save_linux_secret_service_vault_key(value) else None
    if current == "win32":
        return "credential_manager" if save_windows_credential_vault_key(value) else None
    return None


def vault_backup_command(source: str, *, platform: str | None = None) -> str | None:
    """A terminal command the owner can run locally to view and back up the Vault key."""
    current = sys.platform if platform is None else platform
    if source == "keychain":
        account = shlex.quote(keychain_account())
        service = shlex.quote(KEYCHAIN_SERVICE)
        return f"security find-generic-password -s {service} -a {account} -w"
    if source == "secret_service":
        account = shlex.quote(keychain_account())
        service = shlex.quote(KEYCHAIN_SERVICE)
        return f"secret-tool lookup service {service} account {account}"
    if source == "key_file":
        if current == "win32":
            escaped = str(paths.key_file()).replace("'", "''")
            return f"Select-String -Path '{escaped}' -Pattern '^ATLAS_VAULT_KEY='"
        return f"grep '^ATLAS_VAULT_KEY=' {shlex.quote(str(paths.key_file()))}"
    return None


def replace(names: Collection[str], lines: Mapping[str, str]) -> None:
    """The key file with every line of `names` gone and `lines` added at its end, each
    `NAME=value`; unchanged, it isn't written."""
    path = paths.key_file()
    before = path.read_bytes() if path.is_file() else b""
    kept: list[bytes] = []
    for line in before.splitlines(keepends=True):
        parsed = _parse_line(line.decode(errors="replace"))
        if parsed is None or parsed[0] not in names:
            kept.append(line)
    if lines and kept and not kept[-1].endswith(b"\n"):
        kept[-1] += b"\n"
    after = b"".join(kept) + "".join(f"{name}={value}\n" for name, value in lines.items()).encode()
    if after == before:
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, staged = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as file:
            file.write(after)
            file.flush()
            os.fsync(file.fileno())
        os.replace(staged, path)
    except BaseException:
        Path(staged).unlink(missing_ok=True)
        raise
