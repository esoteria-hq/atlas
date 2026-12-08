"""User-owned custom webhook configuration and bounded signed delivery contracts."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type WebhookFieldKind = Literal["string", "number", "boolean"]
type WebhookValue = str | int | float | bool | None


class WebhookField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")
    kind: WebhookFieldKind
    required: bool = False


class WebhookCreateParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    routine_id: str = Field(min_length=1, max_length=128)
    fields: list[WebhookField] = Field(min_length=1, max_length=16)


class WebhookParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    route: str = Field(pattern=r"^[0-9a-f]{32}$")


class WebhookChangeParams(Keyed, WebhookParams):
    """WebhookParams for a method that changes something: with its request key."""


class WebhookSetupResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    route: str
    path: str
    secret: str
    callback_url: str | None = None
    signature_policy: str = "v1=HMAC-SHA256(secret, timestamp + ':' + raw-body); five-minute window"


class WebhookDelivery(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    delivery_id: str = Field(min_length=1, max_length=128)
    event_kind: str = Field(min_length=1, max_length=100)
    resource: str = Field(min_length=1, max_length=200)
    data: dict[str, WebhookValue] = Field(max_length=16)


class WebhookReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    duplicate: bool


class WebhookHistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    delivery_id: str
    received_at: float
    generation: int


class WebhookHistoryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verified: bool
    generation: int
    deliveries: list[WebhookHistoryEntry]


class WebhookListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    routine_id: str = Field(min_length=1, max_length=128)


class WebhookBindingView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    route: str
    path: str
    callback_url: str | None = None
    fields: list[WebhookField]
    verified: bool
    generation: int


class WebhookListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    webhooks: list[WebhookBindingView]
