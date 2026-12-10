"""Brief execution, delivery and built-in routine settings on the profile socket."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed
from atlas.config import BriefLead
from atlas.store.brief_notes import BriefMeetings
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


def _is_unset(value: object) -> bool:
    return value is None or value is False or value == "" or value == []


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
    meeting_id: str | None = Field(default=None, exclude_if=_is_unset)
    starts_at: str | None = Field(default=None, exclude_if=_is_unset)
    task_id: str
    skill_id: str = Field(
        default="",
        exclude_if=_is_unset,
        description="The brief skill that wrote it; empty for a file.",
    )
    skill_version: str = Field(default="", exclude_if=_is_unset)
    preview: str = Field(
        default="",
        description=(
            "The line under its title: a brief's first line of words; a file's line Atlas "
            "wrote when it saved it, else its first sentence, else empty."
        ),
    )
    made_in: str = Field(
        default="",
        exclude_if=_is_unset,
        description=(
            "Where a file document was made, as the user knows it: its chat's name, its "
            "routine's, or the heading of the card of Atlas's own work that made it."
        ),
    )
    read_at: float | None = None
    file_id: str | None = Field(
        default=None,
        exclude_if=_is_unset,
        description=(
            "The published file a chat document or routine report is, which the reader "
            "previews, and its name, whose ending says what kind of file it is (a web "
            "page has its own icon)."
        ),
    )
    file_name: str | None = Field(default=None, exclude_if=_is_unset)
    page: bool = Field(
        default=False,
        exclude_if=_is_unset,
        description="A web page or a Canvas: a page the reader draws, with the dashboard icon.",
    )
    routine_id: str | None = Field(
        default=None,
        exclude_if=_is_unset,
        description="The routine whose run made a routine report.",
    )
    session_id: str | None = Field(
        default=None,
        exclude_if=_is_unset,
        description=(
            "The session of the work a file document belongs to: for a chat document the chat, "
            "which Open the chat opens, even when a Subagent of that chat made the file."
        ),
    )
    area: WorkArea | None = Field(
        default=None,
        exclude_if=_is_unset,
        description="The work area of that work's chat; null for none.",
    )
    sources: list[DocumentSource] = Field(
        default_factory=list[DocumentSource],
        description=(
            "What a brief was written from: in the list its first few, with how many more "
            "besides; an opened document has them all."
        ),
    )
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
    pre_lead: BriefLead
    pre_meetings: BriefMeetings = Field(
        description=(
            "Which meetings get a pre-meeting brief, and which a write-up: the same switch the "
            "chat sets."
        )
    )
    post_meetings: BriefMeetings


class BriefConfigureParams(Keyed, BriefWire):
    morning: bool | None = None
    pre: bool | None = None
    post: bool | None = None
    morning_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    pre_lead: BriefLead | None = None
    pre_meetings: BriefMeetings | None = None
    post_meetings: BriefMeetings | None = None
