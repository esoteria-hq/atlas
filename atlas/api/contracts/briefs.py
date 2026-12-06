"""Brief execution, delivery and built-in routine settings on the profile socket."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed
from atlas.work_areas import WorkArea

type BriefKind = Literal["morning", "pre", "post"]
# What Documents lists: a brief's kind, a document Atlas made in a chat, or a routine's report.
type DocumentKind = BriefKind | Literal["document", "routine", "atlas"]


class BriefWire(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BriefParams(Keyed, BriefWire):
    kind: BriefKind
    meeting_id: str | None = Field(default=None, max_length=100)


class BriefRunResult(BriefWire):
    task_id: str
    document_id: str


class DocumentParams(BriefWire):
    id: str = Field(min_length=1, max_length=100)


class DocumentChangeParams(Keyed, DocumentParams):
    """DocumentParams for a method that changes something: with its request key."""


class DocumentSource(BriefWire):
    """Something a brief's run opened, named the way the user knows it: an email's subject and
    sender, a meeting's title and time, a deal's name and stage."""

    title: str
    detail: str = ""


class DocumentSummary(BriefWire):
    id: str
    kind: DocumentKind
    title: str
    for_date: str
    created_at: float
    meeting_id: str | None = None
    starts_at: str | None = None
    task_id: str
    # The brief skill that wrote it; empty for a file.
    skill_id: str = ""
    skill_version: str = ""
    # The line under its title: a brief's first line of words; a file's line Atlas wrote when it
    # saved it, else its first sentence, else empty.
    preview: str = ""
    # Where a file document was made, as the user knows it: its chat's name, its routine's, or
    # the heading of the card of Atlas's own work that made it.
    made_in: str = ""
    read_at: float | None = None
    # The published file a chat document or routine report is, which the reader previews, and
    # its name, whose ending says what kind of file it is (a web page has its own icon).
    file_id: str | None = None
    file_name: str | None = None
    # A web page or a Canvas: a page the reader draws, with the dashboard icon.
    page: bool = False
    # The routine whose run made a routine report.
    routine_id: str | None = None
    # The session of the work a file document belongs to: for a chat document the chat, which
    # Open the chat opens, even when a Subagent of that chat made the file.
    session_id: str | None = None
    # The work area of that work's chat; null for none.
    area: WorkArea | None = None
    # What a brief was written from: in the list its first few, with how many more besides; an
    # opened document has them all.
    sources: list[DocumentSource] = Field(default_factory=list[DocumentSource])
    more_sources: int = 0


class Document(DocumentSummary):
    body: str


class EmptyParams(BriefWire):
    pass


class DocumentListResult(BriefWire):
    documents: list[DocumentSummary]
    today: str


class DocumentGetResult(BriefWire):
    document: Document | None = None


class DocumentReadResult(BriefWire):
    read_at: float


class BriefSettings(BriefWire):
    morning: bool
    pre: bool
    post: bool
    morning_time: str
    timezone: str | None


class BriefConfigureParams(Keyed, BriefWire):
    morning: bool | None = None
    pre: bool | None = None
    post: bool | None = None
    morning_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
