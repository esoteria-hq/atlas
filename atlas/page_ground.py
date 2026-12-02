"""The ground of a page's suggestions (.scratch/personal-suggestions/spec.md, decision 3): what
Atlas knows about the user, their day, the page's subject and what was asked there, as typed data
built by pure reads (`atlas.api.page_grounds`), and the one place it becomes text for the model:
fenced, every part within its count and its characters (`CAPS`), the whole within `GROUND_CHARS`,
every line cleaned as a page's line is and unable to close a fence. `keyed` is what of it the kept
answer's key covers: the parts a suggestion can rest on, never those that only add colour."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Literal, cast

FENCES = ("<<<GROUND", "GROUND>>>")
# Every fence the side call sends material in: no line of the page or its ground may close one.
MATERIAL_FENCES = ("<<<PAGE", "PAGE>>>", *FENCES)


# The most of a waiting draft's own words a line naming it carries: its subject and the start of
# its body, room for the greeting and the two or three sentences where a reply says what it gives
# ("Here are the revised terms with a two-year option, the first year flat"). Without them three
# suggestions prepared again what a draft already held (the final verdict on `b4cf179b`).
DRAFT_CHARS = 240
# What a line naming a draft grows by: "; it says: " and the words.
_SAYS = len("; it says: ") + DRAFT_CHARS


@dataclass(frozen=True)
class Cap:
    """The most lines a part sends, and the most characters each."""

    count: int
    chars: int


# Each part's bound. A list on one line ("Connected apps: …") counts its items and caps each.
CAPS: Mapping[str, Cap] = {
    "name": Cap(1, 100),
    "addresses": Cap(5, 100),
    # Memory as the chat's prompt shows it, USER.md first: its first lines are who the user is.
    "memory": Cap(24, 160),
    "apps": Cap(12, 40),
    "skills": Cap(10, 40),
    "recent chats": Cap(5, 80),
    "today": Cap(1, 40),
    "meetings": Cap(5, 160),
    "due": Cap(5, 160),
    "needs you": Cap(5, 160 + _SAYS),
    "unread": Cap(5, 120),
    "subject": Cap(2, 200),
    "agenda": Cap(1, 300),
    "people": Cap(4, 400),
    "deals": Cap(4, 200),
    "promises": Cap(8, 240 + _SAYS),
    "decisions": Cap(5, 200),
    "prepared": Cap(5, 200 + _SAYS),
    "written": Cap(1, 800),
    "open items": Cap(5, 240),
    "meeting": Cap(1, 200),
    "asked": Cap(5, 160),
    "picked": Cap(5, 100),
    "ignored": Cap(5, 100),
}
# The most the rendered ground can be: every part full, with its labels. About 6,500 tokens, room
# for a whole day, a company's people, deals and promises, and the words of the drafts waiting,
# while the page's own lines (80 of 500 characters) stay the larger part of the call.
GROUND_CHARS = 26_000

# Where a meeting stands as of the moment the ground was read, worked out from its start and end.
type MeetingState = Literal["to come", "under way", "over"]
# Where a promise stands as far as Atlas knows. Someone else's ("theirs") is not the user's to
# mark done, and the store does not track it. One the user asked Atlas to do runs in a chat of
# its own, where what Atlas made for it waits on them ("waiting in its chat").
type PromiseState = Literal["open", "overdue", "waiting in its chat", "done", "theirs"]


@dataclass(frozen=True)
class PersonFacts:
    """A Rolodex page's facts: who they are, and who waits on whom."""

    name: str
    # "person" or "company".
    kind: str
    # "VP Sales, Northwind"; a company's industry; "" when the page names neither.
    role: str = ""
    relationship: str = ""
    # A YYYY-MM-DD day; "" when the page has none.
    last_touch: str = ""
    waiting_on_user: bool = False
    # Left out: Atlas drafts nothing to them (they asked not to be written to, or the user said so).
    left_out: bool = False
    # What is owed, each "you owe: …" or "they owe: …" with its due day.
    owes: tuple[str, ...] = ()
    # The page's overview, which Atlas writes from its words in its own time: colour, never in the
    # key, as it lands during a first visit.
    overview: str = ""
    # The fingerprint of the page's words, which the overview summarises: in the key (`keyed`
    # reads every field), never said, and no part of what the facts are.
    words: str = field(default="", compare=False)


@dataclass(frozen=True)
class PromiseFact:
    """A promise made in a meeting, with where it stands as far as Atlas knows."""

    # "you, to Priya" for the user's; "Priya" for someone else's; "unclear".
    whose: str
    task: str
    # A YYYY-MM-DD day, or the words it was said in ("next week"); None when none was said.
    due: str | None
    # The day of the meeting it was made in ("Monday 12 October 2026"), which a due said in words
    # counts from.
    said_on: str
    state: PromiseState
    # A draft to the person it was made to, waiting on the user, for an open or overdue promise
    # of the user's: its heading and what it says; "" when none waits.
    draft: str = ""
    # When that draft, set aside by the user with Not now, comes back; "" when it waits.
    draft_until: str = ""
    # The title of the chat where that draft waits, or where a promise waiting in its chat waits;
    # "" for a draft waiting on Needs you.
    waits_in: str = ""
    # "today", "tomorrow" or "yesterday" for a due day near today, counted by code; "" otherwise.
    when_due: str = ""
    # For a due said in words, how many days ago it was said, counted by code; None otherwise.
    said_days_ago: int | None = None


@dataclass(frozen=True)
class DealFact:
    """A deal on a company's page, as the page gives it; "" for what it leaves out."""

    name: str
    stage: str
    # "84,000 USD".
    amount: str = ""
    # A YYYY-MM-DD day.
    close: str = ""
    next_step: str = ""


@dataclass(frozen=True)
class UserGround:
    name: str = ""
    addresses: tuple[str, ...] = ()
    # The memory blocks' lines, each its words alone: no bullet, label marks or when it was said.
    memory: tuple[str, ...] = ()
    apps: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    recent_chats: tuple[str, ...] = ()


@dataclass(frozen=True)
class DayGround:
    # "Wednesday 18 November 2026".
    today: str = ""
    # Today's meetings still to come, "14:00 Acme renewal, with Priya Shah".
    meetings: tuple[str, ...] = ()
    # Open items due today or overdue.
    due: tuple[str, ...] = ()
    # What waits on the user in Needs you, a draft with what it says: only what Needs you shows
    # (`card_scope.places`).
    needs_you: tuple[str, ...] = ()
    # What waits on the user in one of their chats, each "Draft waiting in the chat “Acme intro”:
    # …": prepared, and never on Needs you (a chat's cards stay in that chat).
    in_chats: tuple[str, ...] = ()
    # What the user set aside on Needs you with Not now, each "Draft set aside by the user until
    # Thursday 19 November, 8:00 am: …": prepared, and waiting on no one.
    set_aside: tuple[str, ...] = ()
    # Unread documents' titles.
    unread: tuple[str, ...] = ()
    # Only what touches the page's subject (its people, its company, its meeting), for a page
    # with one; the whole day for a list page.
    of_the_subject: bool = False


@dataclass(frozen=True)
class MeetingGround:
    title: str
    # "Tuesday 17 November 2026, 09:30 to 09:45".
    when: str
    state: MeetingState
    # The calendar's description of it.
    agenda: str
    people: tuple[PersonFacts, ...]
    promises: tuple[PromiseFact, ...]
    # The Open items that name its people.
    open_items: tuple[str, ...]
    # What Atlas already prepared for it: its brief, its write-up, what waits on the user for its
    # people, on Needs you or in a chat.
    prepared: tuple[str, ...]
    # An excerpt of the write-up, or of the brief before the meeting.
    written: str
    # The next meeting with all of the same people, or "".
    next_meeting: str
    # What the reading of its write-up found decided.
    decisions: tuple[str, ...] = ()
    # Whether its write-up was read into parts: a recorded meeting's once read, never one to come.
    read: bool = False


@dataclass(frozen=True)
class RolodexGround:
    """A person's page."""

    page: PersonFacts
    # The open items that name them.
    open_items: tuple[str, ...]
    # The promises made to or by them on any recorded call, newest call first, each with where it
    # stands: the page's "you owe" line can outlive a promise done.
    promises: tuple[PromiseFact, ...]
    # What waits on the user for them, each as its card is (a draft with what it says, an action,
    # a payment) and where it waits: on Needs you, or in a chat by its title.
    prepared: tuple[str, ...]
    # The last meeting with them that has ended, and the next to come.
    last_meeting: str
    next_meeting: str
    # A meeting with them under way now, "" when none is: never their last meeting.
    under_way: str = ""


@dataclass(frozen=True)
class CompanyGround:
    """A company's page: its deals and people, and what touches any of them."""

    page: PersonFacts
    deals: tuple[DealFact, ...]
    # The person pages at the company, each with the facts a person's page gets.
    people: tuple[PersonFacts, ...]
    # The open items that name the company, one of its deals or one of its people.
    open_items: tuple[str, ...]
    promises: tuple[PromiseFact, ...]
    prepared: tuple[str, ...]
    last_meeting: str
    next_meeting: str
    under_way: str = ""


@dataclass(frozen=True)
class DocumentGround:
    # "morning brief", "pre-meeting brief", "write-up", "routine's report", "document".
    kind: str
    title: str
    # The meeting it is for, with when and where it stands, or "".
    meeting: str
    # Its meeting's people, else the Rolodex pages its lines name.
    people: tuple[PersonFacts, ...]
    # The document itself, and what waits on the user for its people, each as its card is and
    # where it waits.
    prepared: tuple[str, ...]


@dataclass(frozen=True)
class NoSubject:
    """A list page: the Rolodex pages whose whole names its lines hold."""

    related: tuple[PersonFacts, ...] = ()


type SubjectGround = MeetingGround | RolodexGround | CompanyGround | DocumentGround | NoSubject


@dataclass(frozen=True)
class HistoryGround:
    # What the user asked on this page before, newest first.
    asked: tuple[str, ...] = ()
    # Suggestions the user picked lately, and those shown again and again and never picked.
    picked: tuple[str, ...] = ()
    ignored: tuple[str, ...] = ()


@dataclass(frozen=True)
class PageGround:
    user: UserGround
    day: DayGround
    subject: SubjectGround
    history: HistoryGround


_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def clock(moment: datetime) -> str:
    """A time as the app shows it ("10:45 pm", desktop `lib/time.ts` `clockOf`), so a suggestion
    that names one says it the user's way."""
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {'am' if moment.hour < 12 else 'pm'}"


def plain(line: str, chars: int) -> str:
    """`line` on one line, at most `chars` characters, unable to close a fence it is sent in."""
    for fence in MATERIAL_FENCES:
        line = line.replace(fence, " ")
    line = " ".join(line.split())
    return line if len(line) <= chars else f"{line[: chars - 1]}…"


def keyed(ground: PageGround) -> object:
    """What of the ground the kept answer's key covers: who the user is and their memory, the
    subject (a meeting's state, what is prepared, a waiting draft's words among it, and every
    promise's standing; a page's words by their fingerprint, never its overview, written from them
    in Atlas's own time), and what was asked and ignored there. Their connected apps, skills,
    recent chats, their day and what they picked lately anywhere only add colour, and change
    through the day, so they never make a page ask again on their own: one pick would make every
    page ask again."""
    user = ground.user
    return {
        "user": [user.name, list(user.addresses), list(user.memory)],
        "subject": [type(ground.subject).__name__, _without_overviews(asdict(ground.subject))],
        "history": [list(ground.history.asked), list(ground.history.ignored)],
    }


def _without_overviews(value: object) -> object:
    """`value`, an `asdict` of a subject, without any page's overview: its words' fingerprint
    stands for what it summarises."""
    if isinstance(value, dict):
        fields = cast(dict[str, object], value)
        return {k: _without_overviews(v) for k, v in fields.items() if k != "overview"}
    if isinstance(value, list | tuple):
        return [_without_overviews(v) for v in cast(list[object], value)]
    return value


def earns_nothing(ground: PageGround) -> bool:
    """Whether the page's subject earns no suggestion, whatever else Atlas knows: a recorded
    meeting whose write-up's reading found nothing decided or promised (live 2026-11-18 a
    stand-up where nothing was discussed got chips from its people's names and its words on two
    runs of three)."""
    return isinstance(ground.subject, MeetingGround) and _read_empty(ground.subject)


def render(ground: PageGround) -> str:
    """The ground as the model reads it, fenced as material."""
    return "\n".join(
        [
            "What Atlas knows, as material:",
            FENCES[0],
            *_user(ground.user),
            *_day(ground.day),
            *_subject(ground.subject, ground.day.today),
            *_history(ground.history),
            FENCES[1],
        ]
    )


def _lines(part: str, label: str, values: Iterable[str]) -> list[str]:
    cap = CAPS[part]
    kept = [plain(value, cap.chars) for value in values if value.strip()][: cap.count]
    return [f"{label}: {value}" for value in kept]


def _listed(part: str, label: str, values: Iterable[str]) -> list[str]:
    cap = CAPS[part]
    kept = [plain(value, cap.chars) for value in values if value.strip()][: cap.count]
    return [f"{label}: {', '.join(kept)}"] if kept else []


def _user(user: UserGround) -> list[str]:
    return [
        "## The user",
        *_lines("name", "Name", [user.name]),
        *_listed("addresses", "Own addresses", user.addresses),
        *_lines("memory", "Memory", user.memory),
        *_listed("apps", "Connected apps", user.apps),
        *_listed("skills", "Skills", user.skills),
        *_lines("recent chats", "Recent chat", user.recent_chats),
    ]


def _day(day: DayGround) -> list[str]:
    heading = "## Their day, only what touches the page's subject" if day.of_the_subject else ""
    return [
        heading or "## Their day",
        *_lines("today", "Today", [day.today]),
        *_lines("meetings", "Meeting still to come today", day.meetings),
        *_lines("due", "Open item due", day.due),
        *_lines("needs you", "Already prepared, waiting on them in Needs you", day.needs_you),
        *_lines("needs you", "Already prepared", day.in_chats),
        *_lines("needs you", "Already prepared", day.set_aside),
        *_lines("unread", "Already written, unread document", day.unread),
    ]


def _subject(subject: SubjectGround, today: str) -> list[str]:
    match subject:
        case MeetingGround():
            return [
                "## The page's subject: a meeting",
                *_lines("subject", "Meeting", [subject.title]),
                *_lines("subject", "When", [_when(subject, today)]),
                *_lines("agenda", "Agenda", [subject.agenda]),
                *_people(subject.people),
                *_lines("decisions", "Decided", subject.decisions),
                *_lines("promises", "Promise", map(_promise, subject.promises)),
                *_found_nothing(subject),
                *_lines("open items", "Open item naming its people", subject.open_items),
                *_lines("prepared", "Already prepared", subject.prepared),
                *_lines("written", "Atlas wrote", [subject.written]),
                *_lines("meeting", "Next meeting with the same people", [subject.next_meeting]),
            ]
        case RolodexGround():
            return [
                "## The page's subject: a person",
                *_people([subject.page]),
                *_lines("open items", "Open item naming them", subject.open_items),
                *_lines(
                    "promises",
                    _THEIR_PROMISE,
                    map(_promise, subject.promises),
                ),
                *_lines("prepared", "Already prepared", subject.prepared),
                *_lines("meeting", "Last meeting with them", [subject.last_meeting or _NO_MEETING]),
                *_lines("meeting", "Meeting with them under way now", [subject.under_way]),
                *_lines("meeting", "Next meeting with them", [subject.next_meeting]),
            ]
        case CompanyGround():
            return [
                "## The page's subject: a company",
                *_people([subject.page]),
                *_lines("deals", "Deal", map(_deal, subject.deals)),
                *_people(subject.people),
                *_lines("open items", "Open item naming it", subject.open_items),
                *_lines(
                    "promises",
                    _THEIR_PROMISE,
                    map(_promise, subject.promises),
                ),
                *_lines("prepared", "Already prepared", subject.prepared),
                *_lines("meeting", "Last meeting with them", [subject.last_meeting or _NO_MEETING]),
                *_lines("meeting", "Meeting with them under way now", [subject.under_way]),
                *_lines("meeting", "Next meeting with them", [subject.next_meeting]),
            ]
        case DocumentGround():
            return [
                "## The page's subject: a document",
                *_lines("subject", "Document", [f"{subject.kind}: {subject.title}"]),
                *_lines("meeting", "For the meeting", [subject.meeting]),
                *_people(subject.people),
                *_lines("prepared", "Already prepared", subject.prepared),
            ]
        case NoSubject():
            return _people(subject.related, "## People this page names")


def _found_nothing(meeting: MeetingGround) -> list[str]:
    return [_NOTHING_FOUND] if _read_empty(meeting) else []


def _read_empty(meeting: MeetingGround) -> bool:
    return meeting.read and not meeting.decisions and not meeting.promises


# A person or company Atlas holds no past meeting with: their last touch is no call.
_NO_MEETING = "none on record"
_NOTHING_FOUND = "Its write-up's reading: nothing decided or promised"
# A person's or company's promises come from any recorded call that names them, whether or not
# they were on it: never "from a call with them" (P3 on `b4cf179b`).
_THEIR_PROMISE = "Promise made to or by them, on a recorded call"


def _when(meeting: MeetingGround, today: str) -> str:
    said = f"{meeting.when}; {meeting.state}"
    return f"{said} (today is {today})" if today else said


def _people(people: Iterable[PersonFacts], heading: str = "") -> list[str]:
    cap = CAPS["people"]
    lines = [
        f"{_label(facts)}: {plain(_person(facts), cap.chars)}"
        for facts in people
        if _person(facts).strip()
    ][: cap.count]
    return [heading, *lines] if heading and lines else lines


def _label(facts: PersonFacts) -> str:
    return "Company" if facts.kind == "company" else "Person"


def _person(facts: PersonFacts) -> str:
    said = [facts.name, facts.role, facts.relationship]
    if facts.left_out:
        said.append("Left out: Atlas drafts nothing to them")
    if facts.last_touch:
        said.append(f"last in touch {facts.last_touch} by any means")
    if facts.waiting_on_user:
        said.append("waiting on the user's reply")
    said += [*facts.owes, facts.overview]
    return "; ".join(part for part in said if part)


def _deal(deal: DealFact) -> str:
    said = [deal.name, deal.stage, deal.amount]
    if deal.close:
        said.append(f"closes {deal.close}")
    if deal.next_step:
        said.append(f"next step: {deal.next_step}")
    return "; ".join(part for part in said if part)


_STANDING: Mapping[PromiseState, str] = {
    "open": "open",
    "overdue": "overdue",
    "waiting in its chat": "Atlas took it up in a chat, where it waits on the user",
    "done": "done",
    "theirs": "not the user's to keep; Atlas does not track whether it is kept",
}


def _promise(promise: PromiseFact) -> str:
    due = promise.due or ""
    if _ISO_DAY.fullmatch(due):
        due = f" (due {due}, {promise.when_due})" if promise.when_due else f" (due {due})"
    elif due:
        ago = f", {promise.said_days_ago} days ago" if promise.said_days_ago else ""
        due = f' (due "{due}", said on {promise.said_on}{ago})'
    where = f"in the chat “{promise.waits_in}”" if promise.waits_in else "on Needs you"
    waits = (
        f"; a draft to them is set aside by the user until {promise.draft_until}: {promise.draft}"
        if promise.draft and promise.draft_until
        else f"; a draft to them waits {where}: {promise.draft}"
        if promise.draft
        else ""
    )
    standing = _STANDING[promise.state]
    if promise.state == "waiting in its chat" and promise.waits_in:
        standing = f"Atlas took it up in the chat “{promise.waits_in}”, where it waits on the user"
    return f"{promise.whose}: {promise.task}{due}; {standing}{waits}"


def _history(history: HistoryGround) -> list[str]:
    return [
        "## This page before",
        *_lines("asked", "Asked here before", history.asked),
        *_lines("picked", "Picked lately", history.picked),
        *_lines("ignored", "Ignored, never offer", history.ignored),
    ]
