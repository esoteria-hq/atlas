"""Which Atlas this is: the server release's commit stamp beside its code, absent in
development, and the package version."""

import re

from atlas import __version__, paths


def release_build() -> str | None:
    """The actual running code's release stamp, never the current symlink's target."""
    try:
        build = paths.release_file().read_text().strip()
    except FileNotFoundError:
        return None
    return build if re.fullmatch(r"[0-9a-f]{40}", build) else None


def release() -> str:
    """The server release's commit, else the package version."""
    return release_build() or __version__
