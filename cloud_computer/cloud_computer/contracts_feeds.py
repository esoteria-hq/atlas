"""Contracts for public RSS and Atom feed reads, including podcast/media enclosures."""

from pydantic import Field

from cloud_computer.contracts_base import Contract as _Contract
from cloud_computer.contracts_base import TaskFolder, Trigger


class FeedReadRequest(_Contract):
    """An anonymous public feed read bound to an active task execution."""

    session_id: str
    trigger: Trigger
    folder: TaskFolder = None

    task_id: str = Field(min_length=1, max_length=128)
    epoch: int = Field(ge=0, le=2147483647)
    url: str = Field(min_length=1, max_length=2048)
    etag: str | None = Field(default=None, max_length=1024)
    last_modified: str | None = Field(default=None, max_length=1024)


class FeedEnclosure(_Contract):
    """A media enclosure linked from an RSS `<enclosure>` or Atom `<link rel="enclosure">`."""

    url: str = Field(max_length=2048)
    media_type: str | None = Field(default=None, max_length=200)
    length: int | None = Field(default=None, ge=0)


class FeedEntry(_Contract):
    id: str = Field(max_length=2048)
    url: str | None = Field(default=None, max_length=2048)
    title: str = Field(max_length=1000)
    text: str = Field(max_length=8000)
    published_at: str | None = Field(default=None, max_length=100)
    updated_at: str | None = Field(default=None, max_length=100)
    enclosures: list[FeedEnclosure] = Field(default_factory=list[FeedEnclosure], max_length=20)


class FeedPage(_Contract):
    url: str = Field(max_length=2048)
    title: str = Field(default="", max_length=1000)
    entries: list[FeedEntry] = Field(default_factory=list[FeedEntry], max_length=100)
    unchanged: bool = False
    truncated: bool = False
    observed_at: str
    etag: str | None = Field(default=None, max_length=1024)
    last_modified: str | None = Field(default=None, max_length=1024)
