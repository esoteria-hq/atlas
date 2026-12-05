"""Bound messaging callback records, acknowledgements and Meta verification queries."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MessagingCallbackReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    duplicate: bool


class MetaChallenge(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    mode: Literal["subscribe"] = Field(alias="hub.mode")
    verification_token: str = Field(alias="hub.verify_token", min_length=1, max_length=256)
    challenge: str = Field(alias="hub.challenge", min_length=1, max_length=256)


type MessagingProvider = Literal["twilio", "whatsapp_business"]
type CallbackDirection = Literal["inbound", "status"]


class MessagingCallbackEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, allow_inf_nan=False)
    provider: MessagingProvider
    message_id: str = Field(min_length=1, max_length=512)
    direction: CallbackDirection
    status: str = Field(min_length=1, max_length=64)
    sender: str = Field(alias="from", default="", max_length=128)
    recipient: str = Field(alias="to", default="", max_length=128)
    body: str = Field(default="", max_length=65536)
    account_sid: str = Field(default="", max_length=100)
    provider_time: float | None = Field(default=None, gt=0)
    received_at: float = Field(gt=0)
    error: str = Field(default="", max_length=4000)
    num_media: int = Field(default=0, ge=0, le=100)
