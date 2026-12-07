"""External Graph basic notification envelopes and strict Atlas durable acknowledgements."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

type GraphChange = Literal["created", "updated", "deleted"]
type GraphLifecycle = Literal["reauthorizationRequired", "subscriptionRemoved", "missed"]


class GraphNotification(BaseModel):
    model_config = ConfigDict(extra="ignore")
    subscriptionId: str = Field(min_length=1, max_length=200)
    clientState: str = Field(min_length=1, max_length=128)
    resource: str | None = Field(default=None, max_length=2000)
    resourceData: dict[str, str] | None = None
    tenantId: str = Field(default="", max_length=200)
    changeType: GraphChange | None = None
    lifecycleEvent: GraphLifecycle | None = None


class GraphEnvelope(BaseModel):
    model_config = ConfigDict(extra="ignore")
    value: list[GraphNotification] = Field(
        min_length=1,
        description=(
            "Graph batches changes with no documented limit; the callback's body size bounds it."
        ),
    )


class GraphReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    duplicates: int
