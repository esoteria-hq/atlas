"""Atlas release versions: how two compare, and the oldest release this Atlas works with."""

import re

# The first public release (`v0.1.10`); every desktop and cloud computer before it was an internal
# build.
OLDEST_SUPPORTED = "0.1.10"

_STABLE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


def stable_version(value: str) -> tuple[int, int, int]:
    """Reject malformed/prerelease versions rather than guessing compatibility."""
    found = _STABLE.fullmatch(value)
    if found is None:
        raise ValueError("Atlas releases have a stable three-part version, such as 0.1.10")
    return int(found[1]), int(found[2]), int(found[3])


def older_than(version: str, floor: str) -> bool:
    """Whether `version` is older than `floor`; one that isn't a stable version counts as older."""
    try:
        return stable_version(version) < stable_version(floor)
    except ValueError:
        return True
