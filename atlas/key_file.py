"""The profile's key file, keys.env (`atlas.paths.key_file`): one `NAME=value` per line, which the
installer's service reads into the engine's environment as it starts. The engine reads it as
written, for a key given since it started, and changes it by name: every line of any other name
stays byte for byte, and the file, replaced whole, stays readable by the profile's own user only."""

import os
from collections.abc import Collection, Mapping
from pathlib import Path

from atlas import paths


def values(names: Collection[str], path: Path | None = None) -> dict[str, str]:
    """The value of each of `names` the key file (this profile's, or `path`) holds; none when it
    can't be read."""
    try:
        lines = (path or paths.key_file()).read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    pairs = (line.partition("=") for line in lines)
    return {name: value for name, equals, value in pairs if equals and name in names}


def replace(names: Collection[str], lines: Mapping[str, str]) -> None:
    """The key file with every line of `names` gone and `lines` added at its end, each
    `NAME=value`; unchanged, it isn't written."""
    path = paths.key_file()
    before = path.read_bytes() if path.is_file() else b""
    kept = [
        line
        for line in before.splitlines(keepends=True)
        if line.partition(b"=")[0].decode(errors="replace") not in names
    ]
    if lines and kept and not kept[-1].endswith(b"\n"):
        kept[-1] += b"\n"
    after = b"".join(kept) + "".join(f"{name}={value}\n" for name, value in lines.items()).encode()
    if after == before:
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    if hasattr(os, "fchmod"):
        os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(after)
        file.flush()
        os.fsync(file.fileno())
    os.replace(staged, path)
