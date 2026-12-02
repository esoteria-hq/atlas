"""WebSocket method for a client catching up after a reconnect: session.events.since."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.rpc import EventParams


class SessionEventsSinceParams(BaseModel):
    """The client has seen every event of the session through `last_seen`, numbered in `epoch`."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    epoch: str
    last_seen: int = Field(ge=0)


class SessionEventsSinceResult(BaseModel):
    """The events after `last_seen`, oldest first, through `latest_seq`.

    `truncated` means the engine can't give exactly those: it no longer keeps events that far
    back, it stopped without closing the session since (it may have sent events it has lost), or
    the session's numbering started over (`epoch` is the new one). The client then reloads the
    session (`session.resume` and `session.history`) instead of trusting a replay with a hole in
    it. The numbering goes on across an engine restart, so a client that saw every event before
    one carries on without reloading.
    """

    model_config = ConfigDict(extra="forbid")

    events: list[EventParams]
    latest_seq: int
    truncated: bool
    epoch: str
