"""Google Pub/Sub envelopes and strict acknowledgements for verified resource notices."""

from pydantic import BaseModel, ConfigDict, Field


class PubSubMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: str = Field(max_length=100000)
    messageId: str = Field(min_length=1, max_length=200)
    publishTime: str = Field(max_length=100)


class PubSubEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message: PubSubMessage
    subscription: str = Field(max_length=500)


class GmailNotice(BaseModel):
    # Gmail's push writes historyId as a JSON number; it is kept as the API's string form.
    model_config = ConfigDict(extra="ignore", coerce_numbers_to_str=True)
    emailAddress: str = Field(min_length=3, max_length=320)
    historyId: str = Field(min_length=1, max_length=100)


class GoogleEventReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    duplicate: bool


class GoogleEventUnchecked(BaseModel):
    """A Gmail notice's 503 when Atlas couldn't check its sender: Pub/Sub delivers it again."""

    model_config = ConfigDict(extra="forbid")
    error: str
