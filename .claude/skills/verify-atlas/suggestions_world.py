"""What a made-up user of the suggestions corpus (features/suggestions.md) is made of: the seller
(suggestions_seller.py) and the founder-engineer (suggestions_founder.py), by name in
suggestions_users.py. Everything both the fixture engine (suggestions-engine.py: their calendar
and mail on a synthetic Google) and the seed (seed-suggestions.py: memory, Rolodex, meetings,
documents, Open items, What Atlas did) put in a profile is a world's, so the corpus's facts have
one source.

Times are minutes from the anchor (the moment `fixture setup` ran, to the quarter hour) for
today's meetings, and whole days back at a local hour for earlier ones."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any, Literal

type Json = dict[str, Any]
type Turn = tuple[float, str, str]


@dataclass(frozen=True)
class Person:
    slug: str
    name: str
    email: str
    company: str
    title: str
    relationship: str
    colleague: bool = False
    # Days since they and the user last spoke.
    last_touch_days: int | None = None
    waiting_on_user: bool = False
    # (who owes, what, due as days from today) on their page's top block.
    owes: tuple[tuple[str, str, int], ...] = ()
    # What the page says below its top block, after who they are.
    story: str = ""


@dataclass(frozen=True)
class Company:
    slug: str
    name: str
    domain: str
    relationship: str
    industry: str
    # Each as a company page's top block holds it, but its close as `close_in_days` from the run's
    # day, which the seed turns into the page's `close`.
    deals: tuple[Json, ...] = ()
    story: str = ""


@dataclass(frozen=True)
class Meeting:
    event_id: str
    title: str
    # Today's: minutes from the anchor. Earlier: days back, at `local_hour` in the user's zone.
    starts: int
    minutes: int
    guests: tuple[str, ...]
    organizer: str = ""
    days_back: int = 0
    local_hour: float = 15.0
    description: str = ""
    # A recorded call: its transcript (seconds, speaker, words; "You" is the user) and write-up.
    transcript: tuple[Turn, ...] = ()
    write_up: str = ""
    # Words of the user's promise that Atlas already did (sent as an email), for the seed to mark.
    done: str | None = None
    done_email: Json | None = None


@dataclass(frozen=True)
class OpenItem:
    key: str
    text: str
    done_when: str
    next: str
    waiting_on: Literal["user", "them", "atlas", "none"]
    # Minutes from now of its deadline; negative is overdue.
    due_in: int
    people: tuple[str, ...] = ()


@dataclass(frozen=True)
class Mail:
    thread: str
    sender: str
    subject: str
    text: str
    days_back: float


@dataclass(frozen=True)
class World:
    user: str
    name: str
    email: str
    company: str
    about: tuple[str, ...]
    context: tuple[str, ...]
    preferences: tuple[str, ...]
    business: tuple[str, ...]
    selling: tuple[tuple[str, str], ...]
    people: tuple[Person, ...]
    companies: tuple[Company, ...]
    meetings: tuple[Meeting, ...]
    open_items: tuple[OpenItem, ...]
    mail: tuple[Mail, ...]
    morning_brief: tuple[str, str]
    # (meeting event id, title, body) of a pre-meeting brief.
    pre_brief: tuple[str, str, str] | None
    # (routine name, instruction, schedule, report file name, report).
    routine: tuple[str, str, str, str, str] | None
    # (question, answer) of chats Atlas answered today.
    chats: tuple[tuple[str, str], ...]
    # (title, what it says) of a result card of Atlas's own check today.
    result: tuple[str, str] | None
    # Cards waiting on Needs you: (kind, summary, payload).
    cards: tuple[tuple[str, str, Json], ...] = ()
    extra: Json = field(default_factory=dict[str, Any])


def anchor(now: datetime) -> datetime:
    """The quarter hour `now` is in, which every time of today's meetings is measured from."""
    now = now.astimezone(UTC)
    return now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)


def meeting_times(meeting: Meeting, at: datetime, zone: tzinfo) -> tuple[datetime, datetime]:
    if meeting.days_back:
        day: date = at.astimezone(zone).date() - timedelta(days=meeting.days_back)
        hour = int(meeting.local_hour)
        start = datetime.combine(
            day, time(hour, int((meeting.local_hour - hour) * 60)), tzinfo=zone
        ).astimezone(UTC)
    else:
        start = at + timedelta(minutes=meeting.starts)
    return start, start + timedelta(minutes=meeting.minutes)


def day_left_problem(world: World, at: datetime, zone: tzinfo) -> str | None:
    """Why today's meetings can't all fall on today in the user's zone, or None."""
    local = at.astimezone(zone)
    for meeting in world.meetings:
        if meeting.days_back:
            continue
        start, end = meeting_times(meeting, at, zone)
        if start.astimezone(zone).date() != local.date() or end.astimezone(zone).date() != (
            local.date()
        ):
            return (
                f"{meeting.title} would fall outside today ({local:%H:%M} in the user's zone); "
                "start the run with TZ set to a zone where it is morning, e.g. TZ=Etc/GMT+8"
            )
    return None
