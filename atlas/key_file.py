"""The profile's key file, keys.env (`atlas.paths.key_file`): one `NAME=value` per line, which the
installer's service reads into the engine's environment as it starts. The engine reads it as
written, for a key given since it started, and changes it by name: every line of any other name
stays byte for byte, and the file, replaced whole, stays readable by the profile's own user only."""

import hashlib
import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Collection, Mapping
from pathlib import Path

from atlas import paths

KEYCHAIN_SERVICE = "ai.esoteria.atlas"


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
    default = (Path.home() / ".atlas").resolve()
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
            timeout=3.0,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None


def vault_backup_command(source: str) -> str | None:
    """A terminal command the owner can run locally to view and back up the Vault key."""
    if source == "keychain":
        account = shlex.quote(keychain_account())
        service = shlex.quote(KEYCHAIN_SERVICE)
        return f"security find-generic-password -s {service} -a {account} -w"
    if source == "key_file":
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
