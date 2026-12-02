"""Granola's hosted MCP server as `FakeMcpVendor` serves it, with the user's meeting notes: its MCP
address `https://mcp.granola.ai/mcp`, its protected-resource metadata at that host's root, and its
sign-in server at mcp-auth.granola.ai, which registers public clients (`/oauth2/register`) and reads
client descriptions too, as Granola's public metadata said on 2026-11-09. Its tools list the user's
meetings and give one meeting's notes and transcript, read-only, from the meetings it holds when
asked."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html import escape

from tests.fakes.fake_mcp_vendor import FakeMcpVendor, Json, McpVendor, VendorUser


def _nobody(user: VendorUser, credits: float) -> Json:
    return {}


GRANOLA = McpVendor(
    app="granola",
    mcp_url="https://mcp.granola.ai/mcp",
    resource="https://mcp.granola.ai/mcp",
    metadata_at_path=False,
    issuer="https://mcp-auth.granola.ai",
    authorize_path="/oauth2/authorize",
    token_path="/oauth2/token",
    register_path="/oauth2/register",
    revoke_path=None,
    scopes=(),
    account_tool=None,
    account=_nobody,
    reads_descriptions=True,
)

_READ_ONLY: Json = {"readOnlyHint": True}


@dataclass(frozen=True)
class GranolaMeeting:
    """One meeting Granola took notes in: its notes and transcript as Granola keeps them."""

    id: str
    title: str
    start: datetime
    attendees: tuple[str, ...]
    notes: str
    transcript: str


def written(meeting: GranolaMeeting) -> str:
    """The meeting's date as Granola's tools write it, in its own offset: `Oct 9, 2026 1:00 PM GMT`,
    `Jul 8, 2026 5:30 PM GMT+2`."""
    at = meeting.start
    minutes = int((at.utcoffset() or timedelta()).total_seconds() // 60)
    hours, rest = divmod(abs(minutes), 60)
    zone = "GMT" + (f"{'-' if minutes < 0 else '+'}{hours}" if minutes else "")
    zone += f":{rest:02d}" if rest else ""
    return f"{_day(at)} {at.hour % 12 or 12}:{at:%M} {at:%p} {zone}"


def _day(at: datetime) -> str:
    return f"{at:%b} {at.day}, {at.year}"


def meetings_data(meetings: list[GranolaMeeting], *, notes: bool = False) -> str:
    """Granola's answer listing `meetings` (its `list_meetings` and `get_meetings`): XML-like
    text, one `<meeting>` each with its id, title and date, and who was there in
    `<known_participants>` (`Name (note creator) <address>, Name <address>`); `notes` adds each
    one's `<summary>`."""
    rows: list[str] = []
    for meeting in meetings:
        people = ", ".join(
            f"{a.split('@')[0].title()}{' (note creator)' if i == 0 else ''} <{a}>"
            for i, a in enumerate(meeting.attendees)
        )
        summary = f"<summary>{escape(meeting.notes)}</summary>" if notes else ""
        title = escape(meeting.title)
        rows.append(
            f'<meeting id="{meeting.id}" title="{title}" date="{written(meeting)}">'
            f"<known_participants>{escape(people)}</known_participants>{summary}</meeting>"
        )
    days = sorted(m.start for m in meetings)
    span = f' from="{_day(days[0])}" to="{_day(days[-1])}"' if days else ""
    return f'<meetings_data{span} count="{len(meetings)}">' + "\n".join(rows) + "</meetings_data>"


def granola(
    clock: Callable[[], datetime],
    meetings: list[GranolaMeeting],
    *,
    listing: str = "list_meetings",
) -> FakeMcpVendor:
    """A Granola account holding `meetings`, its tools answering from them as they stand, in the
    shape Granola's own answers take (`meetings_data`). `listing` names its listing tool:
    `list_meetings`, asked with no arguments, as Granola's MCP page names it, or `search_meetings`,
    which needs the first and last day (`from_date`, `to_date`) as another client found it does."""

    def found(meeting_id: object) -> GranolaMeeting | None:
        return next((m for m in meetings if m.id == str(meeting_id)), None)

    def between(given: Json) -> str:
        first, last = given.get("from_date"), given.get("to_date")
        return meetings_data(
            [
                m
                for m in meetings
                if listing == "list_meetings"
                or str(first) <= m.start.astimezone(UTC).date().isoformat() <= str(last)
            ]
        )

    fake = FakeMcpVendor(clock, GRANOLA)
    fake.add_tool(
        listing,
        between,
        description="List the user's Granola meetings with their titles, dates and attendees.",
        input_schema=None
        if listing == "list_meetings"
        else {
            "type": "object",
            "properties": {
                "from_date": {"type": "string"},
                "to_date": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["from_date", "to_date"],
        },
        annotations=_READ_ONLY,
    )
    fake.add_tool(
        "get_meetings",
        lambda given: meetings_data(
            [m for m in map(found, given.get("meeting_ids", [])) if m], notes=True
        ),
        description="Get the notes Granola wrote for the given meetings.",
        input_schema={
            "type": "object",
            "properties": {"meeting_ids": {"type": "array", "items": {"type": "string"}}},
            "required": ["meeting_ids"],
        },
        annotations=_READ_ONLY,
    )
    fake.add_tool(
        "get_meeting_transcript",
        lambda given: (
            {"transcript": meeting.transcript}
            if (meeting := found(given.get("meeting_id")))
            else {"error": "No such meeting."}
        ),
        description="Get the full transcript of one Granola meeting.",
        input_schema={
            "type": "object",
            "properties": {"meeting_id": {"type": "string"}},
            "required": ["meeting_id"],
        },
        annotations=_READ_ONLY,
    )
    return fake
