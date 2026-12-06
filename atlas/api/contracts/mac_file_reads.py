"""`mac_file.read`: a file on the user's Mac read through the engine, a chunk at a time, from the
Mac that has it, for a window with no Mac of its own to read from (the website)."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class MacFileReadParams(BaseModel):
    """Up to 1 MiB from `offset`. The first ask (`fingerprint` null, any Mac with Files on, the
    one used last first) learns the file's fingerprint and the Mac's `device_id`; every later one
    passes both back, so the same Mac answers and a file changed between chunks is refused."""

    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1)
    offset: Annotated[int, Field(ge=0)] = 0
    fingerprint: str | None = None
    device_id: str | None = None


class MacFileReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Its name and its folder, as the user sees them ("~/Work").
    name: str
    folder: str
    # The whole file's size in bytes.
    size: int
    # These bytes, base64; they reach the end of the file when `end`.
    data: str
    end: bool
    # SHA-256 of the whole file's contents, hex.
    fingerprint: str
    # The Mac that read it.
    device_id: str
    device_name: str
