"""LinkedIn's connections file on the WebSocket (rolodex.upload_linkedin, rolodex.linkedin_file):
the Connections.csv from LinkedIn's download, or a part of it, kept for a reading to read into the
Rolodex's pages; and the last file handed in."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class RolodexUploadLinkedinParams(Keyed):
    """LinkedIn's Connections.csv as the user handed it in (the desktop takes it out of the zip):
    its file name and text, LinkedIn's notes and header first. A large file goes in parts, each
    with the header; every part after the first `continues` the file."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    text: str
    continues: bool = False


class RolodexUploadLinkedinResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connections: int = Field(
        description=(
            "The lines of this part that hold something, its header and LinkedIn's notes aside."
        )
    )


class RolodexLinkedinFileParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RolodexLinkedinFileResult(BaseModel):
    """The last LinkedIn file handed in: when (Unix seconds; None before the first) and about how
    many connections it held, and whether it is over three months old."""

    model_config = ConfigDict(extra="forbid")

    read_at: float | None
    connections: int
    stale: bool
