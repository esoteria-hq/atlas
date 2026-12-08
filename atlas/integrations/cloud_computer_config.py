"""Where Atlas browses (its cloud computer, Atlas's Chrome on the user's own computer, or nowhere),
the configuration and keys behind each, independent of transport lifetime."""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from atlas import config, paths
from atlas.browsing_place import WhereAtlasBrowses as WhereAtlasBrowses
from atlas.browsing_place import (
    atlas_chrome_address,
    chrome_started,
    has_browser,
    save_atlas_chrome_address,
)
from atlas.browsing_place import where_atlas_browses as where_atlas_browses
from atlas.integrations.machine_broker import MachineBroker

if TYPE_CHECKING:
    from atlas.integrations.cloud_computer import CloudComputer
logger = logging.getLogger(__name__)


def cloud_computer_configured() -> bool:
    """Whether the profile has a whole cloud computer, with Shell, files and its Screen
    (`config.has_cloud_computer`); Atlas's Chrome alone isn't one."""
    return config.has_cloud_computer()


def browser_configured() -> bool:
    """Whether Atlas has a browser to drive: its cloud computer's, or Atlas's Chrome
    (`browsing_place.has_browser`)."""
    return has_browser()


def whole_cloud_computer[T](computer: T | None) -> T | None:
    """The engine's client `computer` when it reaches a whole cloud computer, with its commands,
    files, repositories and Screen; None for Atlas's Chrome, which only browses, or for none.
    Only Atlas's Chrome is withheld: a client the engine was handed is followed as it always was."""
    if computer is None or where_atlas_browses() == "atlas_chrome":
        return None
    return computer


def save_cloud_computer(address: str, key: str) -> None:
    """Give the profile its cloud computer: its address in config.yaml and its key in the
    profile's credentials (0600). ValueError for an address that isn't one or an empty key."""
    if not key:
        raise ValueError("The cloud computer's key is empty.")
    config.save_cloud_computer_address(address)
    _write_private(paths.cloud_computer_key(), key)


def set_up_atlas_chrome(port: int) -> str:
    """Give the profile Atlas's Chrome on this computer at `port`: its key in the profile's
    credentials, made once and kept after, the key's SHA-256 for its service, and config.yaml's
    `atlas_chrome:` line; the address it returns. ValueError for a port that isn't one, before
    anything is written."""
    if not 0 < port < 65536:
        raise ValueError(f"{port} isn't a port, 1 to 65535.")
    key_file = paths.atlas_chrome_key()
    key = key_file.read_text().strip() if key_file.is_file() else ""
    if not key:
        key = secrets.token_urlsafe(32)
        _write_private(key_file, key)
    folder = paths.atlas_chrome_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    _write_private(folder / "key.sha256", hashlib.sha256(key.encode()).hexdigest())
    chrome_started()
    return save_atlas_chrome_address(port)


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, staged = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as file:
            file.write(text)
        os.replace(staged, path)
    except BaseException:
        Path(staged).unlink(missing_ok=True)
        raise


def cloud_computer_from_config() -> CloudComputer | None:
    """The client for where Atlas browses (`where_atlas_browses`): the cloud computer the profile
    names in config.yaml, with the key in its credentials, woken through the machine broker where
    there is one; else Atlas's Chrome, which nothing wakes; None when neither is set up."""
    from atlas.integrations.cloud_computer import CloudComputer

    match where_atlas_browses():
        case "cloud_computer":
            address = config.cloud_computer_address()
            assert address is not None
            # On the server the broker's folder is there from boot, kept while the broker
            # restarts; the socket in it may come a moment later. In development there is none.
            broker = paths.MACHINE_BROKER_SOCKET
            waker = MachineBroker(broker) if broker.parent.is_dir() else None
            key = paths.cloud_computer_key().read_text().strip()
            return CloudComputer(address, key, waker=waker)
        case "atlas_chrome":
            address = atlas_chrome_address()
            assert address is not None
            return CloudComputer(address, paths.atlas_chrome_key().read_text().strip())
        case "none":
            if config.cloud_computer_address() is not None:
                logger.warning(
                    "config.yaml names a cloud computer but %s is missing",
                    paths.cloud_computer_key(),
                )
            return None


_dynamic_chrome: tuple[tuple[str, str], CloudComputer] | None = None


def resolve_cloud_computer(current: CloudComputer | None) -> CloudComputer | None:
    """Return `current` if already set, or lazily resolve a newly-enabled Atlas's Chrome client
    without requiring an engine restart."""
    global _dynamic_chrome
    if current is not None:
        return current
    if where_atlas_browses() != "atlas_chrome":
        return None
    address = atlas_chrome_address()
    key_path = paths.atlas_chrome_key()
    if not address or not key_path.is_file():
        return None
    key = key_path.read_text().strip()
    if not key:
        return None
    identity = (address, key)
    if _dynamic_chrome is not None and _dynamic_chrome[0] == identity:
        return _dynamic_chrome[1]
    from atlas.integrations.cloud_computer import CloudComputer

    client = CloudComputer(address, key)
    _dynamic_chrome = (identity, client)
    return client
