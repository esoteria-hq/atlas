"""Where a test finds a secret Atlas keeps: the credentials folder's files are sealed
(`tokens.write_private`), so a test reads them opened, as the engine does."""

import json
from pathlib import Path

from atlas.integrations.tokens import read_private


def files_holding(home: Path, secret: str | bytes, *, outside: str | None = None) -> list[Path]:
    """Every file under `home` holding `secret` in its bytes or, for a sealed credentials file,
    once opened; but those with a folder named `outside` on their path."""
    wanted = secret.encode() if isinstance(secret, str) else secret
    return [
        path
        for path in sorted(home.rglob("*"))
        if path.is_file()
        and (outside is None or outside not in path.parts)
        and wanted in _as_kept(path)
    ]


def _as_kept(path: Path) -> bytes:
    raw = path.read_bytes()
    if path.parent.name != "credentials" or path.suffix != ".json":
        return raw
    try:
        return json.dumps(read_private(path)).encode()
    except ValueError:
        return raw
