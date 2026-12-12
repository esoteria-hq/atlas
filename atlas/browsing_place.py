"""Where Atlas browses, read from the profile's config.yaml: its cloud computer, Atlas's Chrome on
the user's own computer (a self-hosted Atlas with no cloud computer), or nowhere.

    atlas_chrome: http://127.0.0.1:8791   # Atlas's Chrome on this computer; a cloud computer wins
"""

import json
import sys
from dataclasses import asdict, dataclass
from typing import Literal, cast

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


def forget_atlas_chrome() -> None:
    """Name no Atlas's Chrome (`atlas_chrome: null`), its key and profile kept: the installer's
    word that its Chrome can't start, so the engine browses nowhere until
    `save_atlas_chrome_address` names it again."""
    config.save_line("atlas_chrome", "null")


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


# The installer's own one line (scripts/install.sh's head), which sets Atlas up again on this
# computer and keeps its profile.
INSTALL_LINE = (
    "curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash"
)

# Why Atlas's Chrome can't start, kept beside its profile: the installer's words, or the engine's
# when the service refused a page for it (HTTP 424).
_CANT_START = "cant-start.json"


@dataclass(frozen=True, slots=True)
class ChromeCantStart:
    """Why Atlas can't browse on this computer, in the user's words: `why` its Chrome can't start,
    `fix` what to do about it, and `command`, the one to run for it, when there is one."""

    why: str
    fix: str
    command: str | None = None


def chrome_cant_start() -> ChromeCantStart | None:
    """Why Atlas's Chrome can't start on this computer; None while nothing says it can't, or a
    cloud computer browses instead."""
    if config.has_cloud_computer():
        return None
    try:
        raw: object = json.loads(
            (paths.atlas_chrome_dir() / _CANT_START).read_text(encoding="utf-8")
        )
        if not isinstance(raw, dict):
            return None
        said = cast(dict[str, object], raw)
        command = said.get("command")
        return ChromeCantStart(
            str(said["why"]), str(said["fix"]), command if isinstance(command, str) else None
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def note_chrome_cant_start(said: ChromeCantStart) -> None:
    """Keep why Atlas's Chrome can't start, replacing what was kept."""
    folder = paths.atlas_chrome_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = folder / (_CANT_START + ".tmp")
    staged.write_text(json.dumps(asdict(said)), encoding="utf-8")
    staged.replace(folder / _CANT_START)


def chrome_started() -> None:
    """Atlas's Chrome started: nothing says it can't any more."""
    (paths.atlas_chrome_dir() / _CANT_START).unlink(missing_ok=True)


def chrome_refused() -> ChromeCantStart:
    """Why, when Atlas's Chrome refused a page because Chrome couldn't start (HTTP 424): only
    Linux's installer starts Chrome once and says why it can't."""
    return ChromeCantStart(
        why="its Chrome stopped starting",
        fix="Run Atlas's install command again: it sets up Atlas's Chrome again"
        + (", starts it once and says what to fix." if sys.platform.startswith("linux") else "."),
    )
