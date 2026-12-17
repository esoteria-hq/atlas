"""Wire contracts for Tailscale enterprise private networks and Trusted Private CAs over `/ws`."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed
from atlas.tailscale_network import DEFAULT_CONTROL_URL, TailscaleStatus


class TailnetDeviceView(BaseModel):
    """One peer device observed on a Tailscale account."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)
    hostname: str = Field(min_length=1, max_length=255)
    tailscale_ip: str = Field(min_length=1, max_length=64)
    tailscale_version: str = Field(default="", max_length=64)
    online: bool = True
    blocks_post_quantum: bool = False


class TailnetAccountView(BaseModel):
    """Configured Tailscale account with DNS rules, connection status, and PQ audit count."""

    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    control_url: str
    magic_dns_suffix: str
    split_dns_domains: list[str]
    is_default: bool
    status: TailscaleStatus
    devices: list[TailnetDeviceView]
    pq_blocker_count: int
    updated_at: float


class TailscaleStateParams(BaseModel):
    """Read all configured Tailscale accounts and the current default."""

    model_config = ConfigDict(extra="forbid")


class TailscaleStateResult(BaseModel):
    """Current Tailscale accounts list and active default account ID."""

    model_config = ConfigDict(extra="forbid")

    accounts: list[TailnetAccountView]
    default_account_id: str | None


class TailscaleSaveParams(Keyed):
    """Create or update a Tailscale account (official or custom Headscale control server)."""

    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=120)
    control_url: str = Field(default=DEFAULT_CONTROL_URL, min_length=1, max_length=512)
    magic_dns_suffix: str = Field(default="", max_length=255)
    split_dns_domains: list[str] = Field(default_factory=list[str], max_length=64)
    is_default: bool = False
    status: TailscaleStatus = "disconnected"
    devices: list[TailnetDeviceView] = Field(
        default_factory=list[TailnetDeviceView], max_length=512
    )


class TailscaleIdParams(Keyed):
    """Identify one Tailscale account for default switching or removal."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)


class TrustedCaView(BaseModel):
    """Public metadata for one installed Trusted Private CA certificate (no private keys)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    subject_cn: str
    issuer_cn: str
    sha256_fingerprint: str
    not_before: str
    not_after: str
    created_at: float


class TrustedCaListParams(BaseModel):
    """List installed Trusted Private CA certificates."""

    model_config = ConfigDict(extra="forbid")


class TrustedCaListResult(BaseModel):
    """Installed Trusted Private CA certificates, max limit, and active bundle flag."""

    model_config = ConfigDict(extra="forbid")

    certs: list[TrustedCaView]
    max_certs: int
    bundle_active: bool


class TrustedCaAddParams(Keyed):
    """Install one validated public PEM CA certificate (max 2 per profile)."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="", max_length=120)
    pem: str = Field(min_length=1, max_length=65536)


class TrustedCaRemoveParams(Keyed):
    """Remove an installed Trusted Private CA certificate by ID."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=128)
