"""WebSocket method that proves a connection is alive: ping, the desktop's heartbeat."""

from pydantic import BaseModel, ConfigDict


class PingParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
