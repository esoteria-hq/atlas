"""Cross-device sync state, read cursors, pins, reconnect alert routing, and notification
dismissal broadcasts over /ws."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# What kind of item a cross-device pin names.
type PinKind = Literal["session", "library"]
# External alert channel for stuck-routine reconnect notices.
type ReconnectAlertChannel = Literal["none", "slack", "teams"]
# Why other connected devices should close matching OS notification banners.
type NotificationDismissalReason = Literal["session_read", "card_settled", "claimed_elsewhere"]


class SyncStateParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SyncStateResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seen_baseline: float | None = None
    seen_cursors: dict[str, float] = Field(default_factory=dict[str, float])
    pinned_sessions: list[str] = Field(default_factory=list[str])
    pinned_library: list[str] = Field(default_factory=list[str])
    reconnect_alert_channel: ReconnectAlertChannel = "none"
    reconnect_alert_target: str | None = None


class SyncMarkReadParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=256)
    seen_at: float
    last_message_id: str | None = None
    baseline: float | None = None
    device_id: str | None = Field(default=None, max_length=128)


class SyncSetPinParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    kind: PinKind
    item_id: str = Field(min_length=1, max_length=256)
    pinned: bool
    device_id: str | None = Field(default=None, max_length=128)


class SyncSetReconnectAlertsParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    channel: ReconnectAlertChannel
    target: str | None = Field(default=None, max_length=256)
    device_id: str | None = Field(default=None, max_length=128)


class SyncChangedPayload(BaseModel):
    """Broadcast when read cursors, pins, or reconnect alert routing change on any device."""

    model_config = ConfigDict(extra="forbid")

    state: SyncStateResult
    source_device_id: str | None = None


class NotificationDismissedPayload(BaseModel):
    """Broadcast when notices settle on one device so other devices close matching banners."""

    model_config = ConfigDict(extra="forbid")

    notification_ids: list[str] = Field(default_factory=list[str])
    session_ids: list[str] = Field(default_factory=list[str])
    card_ids: list[str] = Field(default_factory=list[str])
    execution_ids: list[str] = Field(default_factory=list[str])
    reason: NotificationDismissalReason = "session_read"
