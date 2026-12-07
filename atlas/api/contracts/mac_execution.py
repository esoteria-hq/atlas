"""Each computer's Execution setting over /ws: Settings reads it for every computer with Commands
switched on and the user changes it (`atlas.store.mac_execution`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# Ask every time (the default), Always allow, Never allow.
type MacExecution = Literal["ask", "always", "never"]


class MacExecutionListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MacExecutionEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str
    name: str
    mode: MacExecution


class MacExecutionListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    computers: list[MacExecutionEntry] = Field(
        description=(
            "Every computer Atlas has seen with Commands switched on, the one seen last first."
        )
    )


class MacExecutionSetParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    device_id: Annotated[str, Field(min_length=1)]
    mode: MacExecution
