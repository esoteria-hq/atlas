"""Payloads for resolving private link titles in chat (Notion, GitHub, Slack)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

type LinkTitleSource = Literal["notion", "github", "slack"]

_MAX_URL_LENGTH = 2048


class LinkTitlesParams(BaseModel):
    """Candidate private URLs from a chat message whose titles should be resolved."""

    model_config = ConfigDict(extra="forbid")

    urls: list[str] = Field(max_length=20)

    @field_validator("urls")
    @classmethod
    def _bounded_urls(cls, urls: list[str]) -> list[str]:
        for url in urls:
            if len(url) > _MAX_URL_LENGTH:
                raise ValueError(f"Each URL must be at most {_MAX_URL_LENGTH} characters.")
        return urls


class LinkTitle(BaseModel):
    """One resolved title for a private URL."""

    model_config = ConfigDict(extra="forbid")

    url: str
    title: str
    source: LinkTitleSource


class LinkTitlesResult(BaseModel):
    """Resolved titles for the private URLs Atlas could read."""

    model_config = ConfigDict(extra="forbid")

    titles: list[LinkTitle]
