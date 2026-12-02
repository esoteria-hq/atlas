"""Desktop compatibility and release provenance; health stays available during recovery."""

from pydantic import BaseModel, ConfigDict

CLIENT_VERSION_SUBPROTOCOL = "atlas-client."
CLIENT_VERSION_HEADER = "x-atlas-client-version"


class Compatibility(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_version: str
    version: str
    build: str | None = None
