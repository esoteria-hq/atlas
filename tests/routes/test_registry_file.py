"""The registry the route broker writes stays readable by the gateway's group, whatever umask the
broker runs under (its unit sets 0077)."""

import os
import stat
from pathlib import Path

from atlas.routes.registry_file import editing


def test_the_written_registry_is_readable_by_root_and_the_gateway_only(tmp_path: Path) -> None:
    registry = tmp_path / "gateway-registry.json"
    old = os.umask(0o077)
    try:
        with editing(registry, tmp_path / "registry.lock", group=None) as document:
            document["profiles"]["rep"] = {}
    finally:
        os.umask(old)

    assert stat.S_IMODE(registry.stat().st_mode) == 0o640
