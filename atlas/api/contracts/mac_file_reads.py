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
    name: str = Field(description='Its name and its folder, as the user sees them ("~/Work").')
    folder: str
    size: int = Field(description="The whole file's size in bytes.")
    data: str = Field(description="These bytes, base64; they reach the end of the file when `end`.")
    end: bool
    fingerprint: str = Field(description="SHA-256 of the whole file's contents, hex.")
    device_id: str = Field(description="The Mac that read it.")
    device_name: str
