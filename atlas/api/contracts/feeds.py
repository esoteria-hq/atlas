"""Profile-local public feed setup through the desktop bridge."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class FeedAddParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1, max_length=2048)
    name: str = Field(min_length=1, max_length=100)


class FeedView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    url: str
    name: str
    observed_at: str | None


class FeedAddResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feed: FeedView


class FeedListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FeedListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feeds: list[FeedView]
    available: bool
    notice: str


class FeedRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    feed_id: str = Field(min_length=1, max_length=128)
