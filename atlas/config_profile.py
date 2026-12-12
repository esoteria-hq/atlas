"""This profile's name, and whether a gateway serves it: the name the gateway routes its links and
sign-ins by, which a profile no gateway serves (a self-hosted Atlas) has none of (`atlas.config`
describes the file)."""

import getpass
import os
import sys
from dataclasses import dataclass

from atlas import paths
from atlas.config_file import load as _load

# The name `atlas serve --profile` gave this process (`serve_as`); None in any other process.
_served_as: str | None = None


def serve_as(name: str) -> None:
    """Names this engine's profile as `atlas serve --profile` does, the name the gateway routes
    its links and sign-ins by, over any other."""
    global _served_as
    _served_as = name


def profile_name() -> str:
    """This profile's name: the one the gateway routes it by (`routed_name`), otherwise the OS
    user name."""
    return routed_name() or _user_name()


def _user_name() -> str:
    if sys.platform == "win32":
        return getpass.getuser()
    import pwd

    try:
        return pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return os.environ.get("USER") or str(os.getuid())


def link_name() -> str:
    """The profile's name in its links and its sign-ins' state: `routed_name`, else `atlas`, which
    names nobody. No gateway reads it there, and the profile takes only a link or state it made."""
    return routed_name() or "atlas"


def self_hosted() -> bool:
    """Whether this Atlas is self-hosted: no gateway serves it (`routed_name`), so it runs on a
    computer of the user's own rather than on Esoteria's server."""
    return routed_name() is None


@dataclass(frozen=True)
class RuntimeCapabilities:
    """What this deployment mode allows or turns on, decided in one place from `self_hosted()`."""

    allow_loopback_endpoints: bool
    local_folders: bool
    local_stdio_mcp: bool
    local_model_servers: bool
    local_embeddings: bool
    local_vault_key_management: bool
    local_cookie_sign_out: bool
    own_web_search_keys: bool
    unrestricted_model_providers: bool
    uncapped_rolodex_spend: bool
    default_enable_optional_mcp: bool
    public_file_shares: bool
    self_hosted_copy: bool


SELF_HOSTED_CAPABILITIES = RuntimeCapabilities(
    allow_loopback_endpoints=True,
    local_folders=True,
    local_stdio_mcp=True,
    local_model_servers=True,
    local_embeddings=True,
    local_vault_key_management=True,
    local_cookie_sign_out=True,
    own_web_search_keys=True,
    unrestricted_model_providers=True,
    uncapped_rolodex_spend=True,
    default_enable_optional_mcp=True,
    public_file_shares=False,
    self_hosted_copy=True,
)

CLOUD_CAPABILITIES = RuntimeCapabilities(
    allow_loopback_endpoints=False,
    local_folders=False,
    local_stdio_mcp=False,
    local_model_servers=False,
    local_embeddings=False,
    local_vault_key_management=False,
    local_cookie_sign_out=False,
    own_web_search_keys=False,
    unrestricted_model_providers=False,
    uncapped_rolodex_spend=False,
    default_enable_optional_mcp=False,
    public_file_shares=True,
    self_hosted_copy=False,
)


def capabilities() -> RuntimeCapabilities:
    """The runtime capabilities for this profile's deployment mode (self-hosted vs Atlas Cloud)."""
    return SELF_HOSTED_CAPABILITIES if self_hosted() else CLOUD_CAPABILITIES


def routed_name() -> str | None:
    """The name the gateway routes this profile's links and sign-ins by: the engine's `--profile`
    (`serve_as`); otherwise `profile:` in config.yaml; otherwise, on the server, the name its
    units give it (ATLAS_HOME `<profile homes>/<name>/.atlas`, as `--profile <name>`), never its
    Linux user's (`atlas-<name>`). None where no gateway serves the profile (a self-hosted Atlas,
    a developer's run), so nobody else can open a link to it."""
    if _served_as:
        return _served_as
    configured = _load(paths.config_file()).get("profile")
    if configured:
        return str(configured)
    home = paths.atlas_home()
    if home == paths.profile_atlas_home(home.parent.name, paths.PROFILE_HOMES):
        return home.parent.name
    return None
