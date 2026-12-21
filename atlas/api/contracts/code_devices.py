"""WebSocket contracts for Atlas Code connected machines and SSH hosts (`code_device.*`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.device import DevicePlatform
from atlas.api.contracts.request_keys import Keyed

type CodeDeviceKind = Literal["local", "desktop", "node", "ssh"]
type SshHostStatus = Literal["available", "connecting", "connected", "error"]


class CodeDeviceEntry(BaseModel):
    """One machine Atlas Code can run workspaces on: this computer, a paired desktop, a headless
    `atlas node` worker, or an SSH-managed remote host."""

    model_config = ConfigDict(extra="forbid")

    device_id: str | None = None
    name: str
    platform: DevicePlatform
    kind: CodeDeviceKind
    online: bool
    ssh_host: str | None = None
    last_seen: float | None = None


class SshHostEntry(BaseModel):
    """One SSH host alias imported from `~/.ssh/config` and its live node connection status."""

    model_config = ConfigDict(extra="forbid")

    alias: str
    hostname: str
    user: str | None = None
    port: int = 22
    proxy_jump: str | None = None
    connected: bool = False
    device_id: str | None = None
    status: SshHostStatus = "available"
    error: str | None = None


class CodeDeviceListParams(BaseModel):
    """List connected machines for Atlas Code and SSH hosts discovered in `~/.ssh/config`."""

    model_config = ConfigDict(extra="forbid")


class CodeDeviceListResult(BaseModel):
    """Connected Atlas Code machines, imported `~/.ssh/config` hosts, and manual pairing hint."""

    model_config = ConfigDict(extra="forbid")

    devices: list[CodeDeviceEntry] = Field(default_factory=list[CodeDeviceEntry])
    ssh_hosts: list[SshHostEntry] = Field(default_factory=list[SshHostEntry])
    manual_command: str = ""


class CodeDeviceConnectSshParams(Keyed):
    """Connect an SSH host from `~/.ssh/config` (or explicit `user@host`) via a reverse tunnel
    and headless `atlas node` worker."""

    model_config = ConfigDict(extra="forbid")

    host: Annotated[str, Field(min_length=1, max_length=200)]
    name: str | None = Field(default=None, min_length=1, max_length=120)
    remote_atlas: str | None = Field(default=None, min_length=1, max_length=240)


class CodeDeviceConnectSshResult(BaseModel):
    """The connected remote machine entry once its `atlas node` worker attaches on `/device`."""

    model_config = ConfigDict(extra="forbid")

    device: CodeDeviceEntry


class CodeDeviceDisconnectSshParams(Keyed):
    """Disconnect a managed SSH tunnel and stop its remote `atlas node` worker."""

    model_config = ConfigDict(extra="forbid")

    host: str | None = Field(default=None, min_length=1, max_length=200)
    device_id: str | None = Field(default=None, min_length=1, max_length=120)


class CodeDeviceDisconnectSshResult(BaseModel):
    """Whether an active SSH node connection was stopped."""

    model_config = ConfigDict(extra="forbid")

    disconnected: bool


class CodeDeviceCreateNodeCommandParams(Keyed):
    """Mint a dedicated per-device token and generate a ready-to-run `atlas node` command for
    pairing a remote Linux, macOS, or GPU machine manually."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=120)]
    ssh_tunnel: bool = False


class CodeDeviceCreateNodeCommandResult(BaseModel):
    """Copyable `atlas node` command (using env-based token delivery) and its token id."""

    model_config = ConfigDict(extra="forbid")

    command: str
    token_id: str
    server_url: str


__all__ = [
    "CodeDeviceConnectSshParams",
    "CodeDeviceConnectSshResult",
    "CodeDeviceCreateNodeCommandParams",
    "CodeDeviceCreateNodeCommandResult",
    "CodeDeviceDisconnectSshParams",
    "CodeDeviceDisconnectSshResult",
    "CodeDeviceEntry",
    "CodeDeviceKind",
    "CodeDeviceListParams",
    "CodeDeviceListResult",
    "SshHostEntry",
    "SshHostStatus",
]
