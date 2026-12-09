"""Atlas release versions: how two compare, and the oldest release this Atlas works with."""

from __future__ import annotations

import re
from typing import Literal

# The first public release (`v0.1.10`); every desktop and cloud computer before it was an internal
# build.
OLDEST_SUPPORTED = "0.1.10"

type ReleaseChannel = Literal["stable", "canary"]
CHANNELS: tuple[ReleaseChannel, ...] = ("stable", "canary")

_STABLE = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
_CANARY = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)-canary\.(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?"
)

type VersionKey = tuple[int, int, int, int, tuple[int, ...]]


def stable_version(value: str) -> tuple[int, int, int]:
    """Reject malformed/prerelease versions rather than guessing compatibility."""
    found = _STABLE.fullmatch(value)
    if found is None:
        raise ValueError("Atlas releases have a stable three-part version, such as 0.1.10")
    return int(found[1]), int(found[2]), int(found[3])


def _version_key(value: str) -> VersionKey:
    """Comparable SemVer key for stable (`0.1.12`) and canary (`0.1.13-canary.1`) versions."""
    stable = _STABLE.fullmatch(value)
    if stable is not None:
        return int(stable[1]), int(stable[2]), int(stable[3]), 1, ()
    canary = _CANARY.fullmatch(value)
    if canary is not None:
        parts = (int(canary[4]), int(canary[5])) if canary[5] is not None else (int(canary[4]),)
        return int(canary[1]), int(canary[2]), int(canary[3]), 0, parts
    raise ValueError(
        "Atlas versions use three-part stable (0.1.10) or canary (0.1.11-canary.1) format"
    )


def channel_version(value: str, channel: ReleaseChannel = "stable") -> VersionKey:
    """Validate `value` against `channel`: stable rejects prereleases; canary accepts both."""
    if channel == "stable":
        major, minor, patch = stable_version(value)
        return major, minor, patch, 1, ()
    if channel == "canary":
        return _version_key(value)
    raise ValueError(f"unknown release channel: {channel}")


def older_than(version: str, floor: str) -> bool:
    """Whether `version` is older than `floor`; malformed versions count as older."""
    try:
        return _version_key(version) < _version_key(floor)
    except ValueError:
        return True
