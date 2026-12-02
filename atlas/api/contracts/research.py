"""Public research source setup, independent of account sign-ins."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from atlas.api.contracts.request_keys import Keyed

type PublicResearchSource = Literal["hacker_news", "polymarket"]


class ResearchSourceView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    enabled: bool
    available: bool
    description: str
    problem: str | None = None


class ResearchSourcesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResearchSourcesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sources: list[ResearchSourceView]


class ResearchEnableParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    source: PublicResearchSource
    enabled: bool
