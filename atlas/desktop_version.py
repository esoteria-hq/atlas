"""Canonical stable desktop versions used by compatibility floors and release promotion."""

import re

# The first public release (`v0.1.10`); every desktop before it was an internal build.
OLDEST_SUPPORTED_DESKTOP = "0.1.10"

_STABLE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


def stable_version(value: str) -> tuple[int, int, int]:
    """Reject malformed/prerelease versions rather than guessing compatibility."""
    found = _STABLE.fullmatch(value)
    if found is None:
        raise ValueError("desktop releases require a stable three-part version")
    return int(found[1]), int(found[2]), int(found[3])
