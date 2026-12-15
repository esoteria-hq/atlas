"""Zero-shared-vault @1Password wire contracts: pairing status, 10-minute approval cards,
RPC methods (`onepassword.*`), and events (`onepassword.login_request`, `onepassword.status`)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type OnePasswordMode = Literal["brokered_oauth", "local_desktop_relay", "disconnected"]
type OnePasswordConnectMode = Literal["brokered_oauth", "local_desktop_relay"]
type OnePasswordRequestStatus = Literal[
    "pending", "approved", "declined", "expired", "ended", "filling", "filled", "failed"
]
type OnePasswordLoginPart = Literal["username", "password", "totp"]


class OnePasswordRequestedLogin(BaseModel):
    """Non-secret description of one requested 1Password login for user approval."""

    model_config = ConfigDict(extra="forbid")

    site: str
    origin: str
    label: str
    parts: list[OnePasswordLoginPart]


class OnePasswordLoginCardView(BaseModel):
    """Brokered @1Password login card shown in chat (never contains credentials)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    task_id: str | None = None
    tool_call_id: str
    goal: str
    reason: str
    logins: list[OnePasswordRequestedLogin]
    status: OnePasswordRequestStatus
    expires_at: float
    error_code: str | None = None
    error_message: str | None = None
    created_at: float
    updated_at: float


class OnePasswordStatusView(BaseModel):
    """Current 1Password pairing status, desktop detection, and active memory lease count."""

    model_config = ConfigDict(extra="forbid")

    connected: bool
    mode: OnePasswordMode
    account_label: str | None = None
    app_version: str | None = None
    auto_fill: bool = False
    active_leases: int = 0
    detected_on_device: bool = False
    detected_platform: str | None = None
    pairing_error: str | None = None


class OnePasswordLoginRequestPayload(BaseModel):
    """Event payload emitted when a 1Password brokered login card opens or updates."""

    model_config = ConfigDict(extra="forbid")

    request: OnePasswordLoginCardView


class OnePasswordStatusPayload(BaseModel):
    """Profile event payload emitted when 1Password connection status or leases change."""

    model_config = ConfigDict(extra="forbid")

    status: OnePasswordStatusView


class OnePasswordStatusParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OnePasswordConnectParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    mode: OnePasswordConnectMode = "local_desktop_relay"
    account_label: Annotated[str, Field(max_length=120)] | None = None
    app_version: Annotated[str, Field(max_length=64)] | None = None
    pairing_token: Annotated[SecretStr, Field(min_length=1, max_length=4096)] | None = None
    auto_fill: bool | None = None


class OnePasswordDisconnectParams(Keyed):
    model_config = ConfigDict(extra="forbid")


class OnePasswordSetPreferenceParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    auto_fill: bool


class OnePasswordDeviceDetectedParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    detected: bool
    platform: Annotated[str, Field(max_length=40)] | None = None
    app_version: Annotated[str, Field(max_length=64)] | None = None


class OnePasswordListRequestsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: Annotated[str, Field(min_length=1)] | None = None


class OnePasswordListRequestsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requests: list[OnePasswordLoginCardView]


class OnePasswordApprovedCredential(BaseModel):
    """Approved transient credential values passed from user approval into memory only."""

    model_config = ConfigDict(extra="forbid")

    origin: Annotated[str, Field(min_length=1, max_length=512)]
    username: Annotated[SecretStr, Field(max_length=512)] | None = None
    password: Annotated[SecretStr, Field(max_length=4096)] | None = None
    totp: Annotated[SecretStr, Field(max_length=64)] | None = None


class OnePasswordApproveLoginParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    request_id: Annotated[str, Field(min_length=1)]
    credentials: Annotated[list[OnePasswordApprovedCredential], Field(min_length=1, max_length=5)]


class OnePasswordDeclineLoginParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    request_id: Annotated[str, Field(min_length=1)]
    fallback_to_form: bool = False


class OnePasswordRetryFillParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    request_id: Annotated[str, Field(min_length=1)]


class OnePasswordRequestResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: OnePasswordLoginCardView
