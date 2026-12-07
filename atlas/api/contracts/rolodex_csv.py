"""A CSV upload on the WebSocket (rolodex.upload_csv): the text of a CSV export from any CRM,
kept for a reading to read into the Rolodex's pages, and how many rows it holds."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class RolodexUploadCsvParams(Keyed):
    """A CSV the user dropped on the Connectors page: its file name and text, header row first."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    text: str


class RolodexUploadCsvResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: int = Field(
        description=(
            "The rows under the header, blank ones aside: a reading writes them onto pages."
        )
    )
