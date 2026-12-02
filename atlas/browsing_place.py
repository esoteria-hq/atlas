"""Where Atlas browses, read from the profile's config.yaml: its cloud computer, Atlas's Chrome on
the user's own computer (a self-hosted Atlas with no cloud computer), or nowhere.

    atlas_chrome: http://127.0.0.1:8791   # Atlas's Chrome on this computer; a cloud computer wins
"""

from typing import Literal

from atlas import config, paths

# A whole cloud computer (hosted, or the Docker one) when config.yaml names it and its key is
# there; else Atlas's Chrome, a browser-only service on the user's own computer, when named with
# its key; else nowhere.
type WhereAtlasBrowses = Literal["cloud_computer", "atlas_chrome", "none"]


def atlas_chrome_address() -> str | None:
    """Where Atlas's Chrome on the user's own computer listens (`atlas_chrome:`); None if
    unnamed."""
    address = config.setting("atlas_chrome")
    return str(address) if address else None


def save_atlas_chrome_address(port: int) -> str:
    """Save where Atlas's Chrome listens on this computer as config.yaml's `atlas_chrome:` line,
    which it returns; ValueError for a port that isn't one."""
    if not 0 < port < 65536:
        raise ValueError(f"{port} isn't a port, 1 to 65535.")
    address = f"http://127.0.0.1:{port}"
    config.save_line("atlas_chrome", address)
    return address


def where_atlas_browses() -> WhereAtlasBrowses:
    """Where Atlas's browser is: a cloud computer wins when both are set."""
    if config.has_cloud_computer():
        return "cloud_computer"
    if atlas_chrome_address() is not None and paths.atlas_chrome_key().is_file():
        return "atlas_chrome"
    return "none"


def has_browser() -> bool:
    """Whether Atlas has a browser to drive: its cloud computer's, or Atlas's Chrome."""
    return where_atlas_browses() != "none"
