"""The subject part of a page's ground (.scratch/personal-suggestions/spec.md, decision 3), looked
up by the subject's id, never parsed from the page's lines: a meeting, a person, a company or a
document, each with what Atlas already prepared for it; and what of the user's day touches it
(`Touch`), which the day part keeps to on a page with a subject. Everything one page's ground reads
more than once (the calendar, the Open items, the cards waiting) is read once, into `Reads`. Pure
reads: no model, no network."""

import json
import re
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, tzinfo
from typing import Any, cast

from atlas.api import card_scope, promise_states, written_documents
from atlas.api.contracts.page_suggestions import PageSubject
from atlas.api.rolodex_overviews import fresh
from atlas.card_kinds import Family, facts
from atlas.page_ground import (
    CAPS,
    DRAFT_CHARS,
    CompanyGround,
    DealFact,
    DocumentGround,
    MeetingGround,
    MeetingState,
    NoSubject,
    PersonFacts,
    PromiseFact,
    RolodexGround,
    SubjectGround,
    clock,
    plain,
)
from atlas.store import (
    approval_attention,
    approvals,
    briefs,
    meetings,
    open_items,
    own_addresses,
    rolodex_pages,
    rolodex_people,
    sessions,
    tasks,
    write_ups,
)
from atlas.store.approvals import Card
from atlas.store.open_items import Item
from atlas.store.rolodex_overview import fingerprint
from atlas.store.rolodex_page_checks import words_of
from atlas.store.rolodex_page_index import IndexedPage

# The fewest letters a Rolodex name has to be found by in a page's lines.
_NAME_CHARS = 4
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
# A card's fields that name the people it reaches.
_RECIPIENTS = ("to", "cc", "bcc", "attendees")
_KIND_WORDS = {
    "morning": "morning brief",
    "pre": "pre-meeting brief",
    "post": "write-up",
    "routine": "routine's report",
}
# A due day near today, by how many days away it is.
_NEAR = {-1: "yesterday", 0: "today", 1: "tomorrow"}
# A promise of the user's whose due was only said in words ("next week") reads as overdue once it
# was said this many days ago and is still open: no due said in words runs longer.
SPOKEN_DUE_OVERDUE_DAYS = 14
# How far back a person's or company's promises are read from the recorded calls.
PROMISES_BACK_DAYS = 60
# What a card waiting on the user is, by its kind's family, said before where it waits.
_WAITING: dict[Family, str] = {
    "draft": "Draft waiting",
    "held_action": "Action waiting for the user's approval",
    "payment": "Payment waiting for the user's approval",
    "rule": "Rule change waiting for the user's answer",
    "atlas_own": "Waiting for the user",
}
# What a card the user set aside with Not now is, by its kind's family: it waits on no one.
_ASIDE: dict[Family, str] = {
    "draft": "Draft",
    "held_action": "Action",
    "payment": "Payment",
    "rule": "Rule change",
    "atlas_own": "Question",
}
# The payload fields that hold a draft's own words, by kind, each with the word it is said
# under: what it is called first, then its body. A website form's are its fields, by label.
_DRAFT_WORDS: Mapping[str, tuple[tuple[str, str], ...]] = {
    "email.send": (("subject", "subject"), ("body", "body")),
    "calendar.change": (("title", "title"), ("description", "description")),
    "slack.send": (("text", ""),),
    "imessage.send": (("text", ""),),
}
# Whose move a point of a page's overview is, as said after it.
_MOVES = {"user": " (your move)", "them": " (their move)", "none": ""}


@dataclass(frozen=True)
class Held:
    """A meeting Atlas keeps, with when it starts and ends and who else is in it."""

    id: str
    start: datetime
    end: datetime
    snapshot: dict[str, Any]
    # Its attendees other than the user, lowercase.
    guests: tuple[str, ...]


@dataclass(frozen=True)
class Reads:
    """What a page's ground reads more than once, read once as of `now`."""

    database: sqlite3.Connection
    now: datetime
    zone: tzinfo
    own: frozenset[str]
    calendar: tuple[Held, ...]
    items: tuple[Item, ...]
    # The cards waiting on the user that are shown somewhere: never one hidden from Needs you by
    # review visibility (`card_scope.places`).
    cards: tuple[Card, ...]
    # When each card the user set aside with Not now comes back, by its id.
    aside: Mapping[str, float] = field(default_factory=dict[str, float])
    # The title of the chat each card waiting in a chat waits in, by its id: a chat's cards stay
    # in that chat, never on Needs you.
    chats: Mapping[str, str] = field(default_factory=dict[str, str])
    # The people Left out (Atlas drafts nothing to them), each name by their handles, lowercase.
    left_out: Mapping[str, str] = field(default_factory=dict[str, str])

    @property
    def today(self) -> date:
        return self.now.astimezone(self.zone).date()

    def until(self, card: Card) -> str:
        """When a card set aside comes back ("Thursday 19 November, 8:00 am"); "" for one that
        waits."""
        back = self.aside.get(card.id)
        if back is None:
            return ""
        moment = datetime.fromtimestamp(back, self.zone)
        return f"{moment:%A %d %B}, {clock(moment)}"

    def where(self, card: Card) -> str:
        """Where a card waiting on the user waits: "in the chat “Acme intro”" for a chat's,
        else "on Needs you"."""
        chat = self.chats.get(card.id)
        return f"in the chat “{chat}”" if chat is not None else "on Needs you"

    def card_line(self, card: Card) -> str:
        """A card said as what it is: waiting where it waits, or set aside until when."""
        family = facts(card.kind).family
        if until := self.until(card):
            return f"{_ASIDE[family]} set aside by the user until {until}: {named(card)}"
        return f"{_WAITING[family]} {self.where(card)}: {named(card)}"


def reads_of(database: sqlite3.Connection, now: datetime, zone: tzinfo) -> Reads:
    own = own_addresses.of_the_user(database)
    waiting = approvals.waiting_cards(database)
    placed = card_scope.places(database, waiting)
    cards = tuple(card for card in waiting if placed[card.id] != "hidden")
    return Reads(
        database=database,
        now=now,
        zone=zone,
        own=own,
        calendar=tuple(_calendar(database, own)),
        items=tuple(open_items.open_now(database)),
        cards=cards,
        aside=approval_attention.until(
            database, [card.id for card in cards if placed[card.id] == "set aside"]
        ),
        chats={
            card.id: chat_title(database, card.session_id)
            for card in cards
            if placed[card.id] == "chat"
        },
        left_out=_left_out(),
    )


def chat_title(database: sqlite3.Connection, session_id: str) -> str:
    """A chat's title as the user's list shows it: "New chat" until it is named."""
    found = sessions.find_session(database, session_id)
    return (found.title if found else None) or "New chat"


def _left_out() -> dict[str, str]:
    """Each person Left out's name, by each of their handles."""
    return {
        handle: page.name
        for page in rolodex_pages.listed("person")
        if page.top.get("left_out")
        for handle in _handles(page)
    }


def left_out_note(reads: Reads, addresses: Iterable[str], words: str = "") -> str:
    """What a line about the user's day adds when someone it names is Left out, by an address
    or by their whole name in `words`; "" when no one is."""
    names = {reads.left_out[a] for a in addresses if a in reads.left_out}
    names |= {name for name in reads.left_out.values() if words and _said(name).search(words)}
    return f" (Left out, Atlas drafts nothing to: {', '.join(sorted(names))})" if names else ""


@dataclass(frozen=True)
class Touch:
    """What of the user's day touches a page's subject: a meeting with one of its people (by
    address, or a company's by its domain), an Open item or a card naming one of them or one of
    the names it goes by (its people's, a company's and its deals'), a document about one of them;
    never what the subject already holds (its own meeting, its documents, the Open items it
    lists). For a meeting (`whole`), another meeting of the day touches it only when it has all
    of its people."""

    addresses: frozenset[str] = frozenset()
    domains: frozenset[str] = frozenset()
    names: tuple[str, ...] = ()
    meetings: frozenset[str] = frozenset()
    documents: frozenset[str] = frozenset()
    items: frozenset[str] = field(default_factory=frozenset[str])
    whole: bool = False

    def meets(self, guests: Iterable[str]) -> bool:
        return any(
            guest in self.addresses or guest.rsplit("@", 1)[-1] in self.domains for guest in guests
        )

    def joins(self, held: Held) -> bool:
        """Whether a meeting of the day touches the subject."""
        if self.whole:
            return bool(self.addresses) and self.addresses <= set(held.guests)
        return self.meets(held.guests)

    def named_in(self, words: str) -> bool:
        return any(_said(name).search(words) for name in self.names if len(name) >= _NAME_CHARS)

    def names_item(self, item: Item) -> bool:
        people = {str(p).lower() for p in cast(list[object], json.loads(item.people_json or "[]"))}
        named = {name.lower() for name in self.names}
        return bool(people & (self.addresses | named)) or self.named_in(f"{item.text}\n{item.next}")

    def reaches(self, card: Card) -> bool:
        return self.meets(_recipients(card)) or self.named_in(heading(card))


def subject_ground(
    reads: Reads, subject: PageSubject | None, lines: Sequence[str]
) -> tuple[SubjectGround, Touch | None]:
    """What the engine holds about the page's subject and what of the day touches it; for a page
    with none, or one it can't find, the Rolodex pages whose whole names the page's lines hold,
    and no touch: the whole day goes."""
    found: tuple[SubjectGround, Touch] | None = None
    if subject is not None and subject.kind == "meeting":
        found = _meeting_ground(reads, subject.id)
    elif subject is not None and subject.kind == "rolodex":
        found = _rolodex_ground(reads, subject.id)
    elif subject is not None:
        found = _document_ground(reads, subject.id, lines)
    return found or (NoSubject(related=tuple(map(_facts, _named_in(lines)))), None)


def meeting_line(held: Held, reads: Reads) -> str:
    """ "Tuesday 17 November, 14:00 Acme renewal, with Priya Shah", and for one to come whose
    brief Atlas finished, that it is written."""
    names = rolodex_pages.person_names(held.guests)
    who = ", ".join(names.get(guest, guest) for guest in held.guests[:4])
    title = held.snapshot.get("title") or "Untitled meeting"
    pre = briefs.newest_pre(reads.database, held.id) if held.start > reads.now else None
    return (
        f"{held.start.astimezone(reads.zone):%A %d %B}, {clock(held.start.astimezone(reads.zone))}"
        f" {title}"
        + (f", with {who}" if who else "")
        + (" (Atlas already wrote its pre-meeting brief)" if pre and not pre[1] else "")
        + left_out_note(reads, held.guests)
    )


def item_line(item: Item, reads: Reads, *, steps: bool = True) -> str:
    """An Open item's words, Atlas's next step on it, when it is due, and who it names that is
    Left out."""
    people = [str(p).lower() for p in cast(list[object], json.loads(item.people_json or "[]"))]
    words = f"{item.text} Atlas's next step: {item.next}" if steps and item.next else item.text
    words += left_out_note(reads, people, f"{item.text}\n{item.next}")
    if item.deadline is None:
        return words
    if item.deadline < reads.now.timestamp():
        return f"{words} (overdue)"
    due = datetime.fromtimestamp(item.deadline, reads.zone)
    return f"{words} (due {due:%A %d %B}, {clock(due)})" if steps else words


def heading(card: Card) -> str:
    return card.heading or card.summary


def named(card: Card) -> str:
    """A card as the ground names it: its heading, and for a draft what it says, so a suggestion
    never prepares again what the draft already holds."""
    says = draft_says(card)
    return f"{heading(card)}; it says: {says}" if says else heading(card)


def draft_says(card: Card) -> str:
    """A draft's own words as its card holds them now, the user's edits among them: its subject
    and the start of its body (a Slack message's or a text's words, an invite's title and
    description, a website form's fields), cleaned as a ground line is and within `DRAFT_CHARS`;
    "" for a card that is no draft. Read from the card, never from the mailbox."""
    payload = cast(dict[str, object], card.payload)
    if card.kind == "browser.send":
        fields = cast(list[dict[str, object]], payload.get("fields") or [])
        parts = [(str(f.get("label") or ""), f.get("value")) for f in fields]
    else:
        parts = [(label, payload.get(name)) for name, label in _DRAFT_WORDS.get(card.kind, ())]
    said = [f'{label} "{value}"'.strip() for label, value in parts if str(value or "").strip()]
    return plain(", ".join(said), DRAFT_CHARS)


def _calendar(database: sqlite3.Connection, own: frozenset[str]) -> list[Held]:
    """Every meeting Atlas keeps with a start; one with no end ends as it starts."""
    found: list[Held] = []
    for identity, snapshot in database.execute("SELECT id, snapshot FROM meetings"):
        meeting = cast(dict[str, Any], json.loads(snapshot))
        start = _moment(meeting.get("start"))
        if start is None:
            continue
        end = _moment(meeting.get("end")) or start
        found.append(Held(str(identity), start, end, meeting, tuple(_guests(meeting, own))))
    return found


def _moment(value: object) -> datetime | None:
    try:
        moment = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def _guests(meeting: dict[str, Any], own: frozenset[str]) -> list[str]:
    guests = cast(list[object], meeting.get("attendees") or [])
    return [str(a).lower() for a in guests if "@" in str(a) and str(a).lower() not in own]


def _said(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)


def _recipients(card: Card) -> list[str]:
    payload = cast(dict[str, object], card.payload)
    found: list[str] = []
    for key in _RECIPIENTS:
        value = payload.get(key)
        for each in cast(list[object], value) if isinstance(value, list) else [value]:
            found += [address.lower() for address in _ADDRESS.findall(str(each or ""))]
    return found


def _waiting_on_the_user(reads: Reads, touch: Touch) -> list[str]:
    """What waits on the user for the subject, each said as what its card is and where it waits
    (on Needs you, or in a chat by its title), or as set aside until when."""
    return [reads.card_line(card) for card in reads.cards if touch.reaches(card)]


def _listed_items(reads: Reads, touch: Touch) -> list[Item]:
    return [item for item in reads.items if touch.names_item(item)][: CAPS["open items"].count]


def _state(held: Held, now: datetime) -> MeetingState:
    if now < held.start:
        return "to come"
    return "under way" if now < held.end else "over"


def _when(held: Held, zone: tzinfo) -> str:
    start, end = held.start.astimezone(zone), held.end.astimezone(zone)
    return f"{start:%A %d %B %Y}, {clock(start)}" + (f" to {clock(end)}" if end > start else "")


def _meeting_ground(reads: Reads, meeting_id: str) -> tuple[MeetingGround, Touch] | None:
    held = next((h for h in reads.calendar if h.id == meeting_id), None)
    if held is None or meetings.meeting(reads.database, meeting_id) is None:
        return None
    pages = [_page_of(guest) for guest in held.guests]
    written = _briefs_of(reads, meeting_id)
    touch = Touch(
        addresses=frozenset(held.guests),
        names=tuple(page.name for page in pages if page),
        meetings=frozenset({meeting_id}),
        documents=frozenset(identity for identity, _, _ in written),
        whole=True,
    )
    items = _listed_items(reads, touch)
    touch = replace(touch, items=frozenset(item.id for item in items))
    parts = write_ups.of_meeting(reads.database, meeting_id)
    said_on = f"{held.start.astimezone(reads.zone):%A %d %B %Y}"
    return (
        MeetingGround(
            title=str(held.snapshot.get("title") or "Untitled meeting"),
            when=_when(held, reads.zone),
            state=_state(held, reads.now),
            agenda=str(held.snapshot.get("agenda") or ""),
            people=_people(held.guests, pages),
            promises=tuple(_promise(reads, p, said_on, held) for p in parts.promises)
            if parts
            else (),
            open_items=tuple(item_line(item, reads) for item in items),
            prepared=(*(line for _, line, _ in written), *_waiting_on_the_user(reads, touch)),
            written=next((body for _, _, body in written), "")[: CAPS["written"].chars],
            next_meeting=_next_with_all(reads, held),
            decisions=tuple(parts.decisions[: CAPS["decisions"].count]) if parts else (),
            read=parts is not None,
        ),
        touch,
    )


def _briefs_of(reads: Reads, meeting_id: str) -> list[tuple[str, str, str]]:
    """The meeting's write-up and its brief before it that Atlas finished, newest kind first:
    each one's id, its line as prepared and its words."""
    post = write_ups.newest_written(reads.database, meeting_id)
    pre = briefs.newest_pre(reads.database, meeting_id)
    found: list[tuple[str, str, str]] = []
    for identity, label in (
        (post[0] if post else None, "Write-up, already written"),
        (pre[0] if pre and not pre[1] else None, "Pre-meeting brief, already written"),
    ):
        doc = written_documents.find(reads.database, identity, reads.zone) if identity else None
        if identity and doc:
            found.append((identity, f"{label}: {doc.title}", doc.body))
    return found


def _next_with_all(reads: Reads, held: Held) -> str:
    """The next meeting after now with every one of `held`'s people, or ""."""
    if not held.guests:
        return ""
    coming = sorted(
        (other.start, other)
        for other in reads.calendar
        if other.start > reads.now and other.id != held.id and set(held.guests) <= set(other.guests)
    )
    return meeting_line(coming[0][1], reads) if coming else ""


def _promise(reads: Reads, promise: write_ups.Promise, said_on: str, held: Held) -> PromiseFact:
    if promise.whose != "user":
        whose = promise.who if promise.whose == "theirs" and promise.who else "unclear"
        return PromiseFact(whose, promise.task, promise.due, said_on, "theirs")
    filed = promise_states.filed_state(reads.database, promise.filed_task)
    due = _day(promise.due)
    said_ago = (reads.today - held.start.astimezone(reads.zone).date()).days
    spoken = due is None and bool(promise.due)
    names = rolodex_pages.person_names(held.guests)
    to = {guest for guest in held.guests if _is_one_of(promise.who, [names.get(guest, guest)])}
    card = next(
        (
            card
            for card in reads.cards
            if facts(card.kind).family == "draft" and to & set(_recipients(card))
        ),
        None,
    )
    draft = named(card) if card and filed not in ("done", "waiting") else ""
    return PromiseFact(
        whose=f"you, to {promise.who}" if promise.who else "you",
        task=promise.task,
        due=promise.due,
        said_on=said_on,
        state="done"
        if filed == "done"
        else "waiting in its chat"
        if filed == "waiting"
        else "overdue"
        if (due is not None and due < reads.today)
        or (spoken and said_ago >= SPOKEN_DUE_OVERDUE_DAYS)
        else "open",
        draft=draft,
        draft_until=reads.until(card) if card and draft else "",
        waits_in=_filed_chat(reads, promise.filed_task)
        if filed == "waiting"
        else reads.chats.get(card.id, "")
        if card and draft
        else "",
        when_due=_NEAR.get((due - reads.today).days, "") if due is not None else "",
        said_days_ago=said_ago if spoken else None,
    )


def _filed_chat(reads: Reads, task_id: str | None) -> str:
    """The title of the chat Atlas took a filed promise up in (`write_up_handlers.tell`)."""
    task = tasks.find(reads.database, task_id) if task_id else None
    return chat_title(reads.database, task.session_id) if task else "New chat"


def _is_one_of(who: str, names: Iterable[str]) -> bool:
    """Whether a promise's person, as the reading wrote them, is one of `names`: a first name
    alone ("Dana") is anyone of `names` it starts; a longer one ("Dana Lee") only the whole
    name."""
    said = who.strip().lower().split()
    return bool(said) and any(
        said == name.lower().split() or (len(said) == 1 and said[0] == name.lower().split()[0])
        for name in names
        if name.strip()
    )


def _day(said: str | None) -> date | None:
    try:
        return date.fromisoformat(said) if said else None
    except ValueError:
        return None


def _rolodex_ground(reads: Reads, path: str) -> tuple[RolodexGround | CompanyGround, Touch] | None:
    try:
        page = rolodex_pages.indexed(path)
    except rolodex_pages.Refused:
        return None
    if page is None:
        return None
    if page.kind == "company":
        return _company_ground(reads, page)
    touch = Touch(addresses=frozenset(_handles(page)), names=(page.name,))
    items = _listed_items(reads, touch)
    touch = replace(touch, items=frozenset(item.id for item in items))
    return (
        RolodexGround(
            page=_facts(page),
            open_items=tuple(item_line(item, reads) for item in items),
            promises=_their_promises(reads, [page.name]),
            prepared=tuple(_waiting_on_the_user(reads, touch)),
            last_meeting=_last_with(reads, touch),
            next_meeting=_next_with(reads, touch),
            under_way=_under_way_with(reads, touch),
        ),
        touch,
    )


def _company_ground(reads: Reads, page: IndexedPage) -> tuple[CompanyGround, Touch]:
    people = rolodex_people.company_people(page)
    deals = cast(list[dict[str, Any]], page.top.get("deals") or [])
    domains = cast(list[object], page.top.get("domains") or [])
    touch = Touch(
        addresses=frozenset(h for person in people for h in _handles(person)),
        domains=frozenset(str(d).lower() for d in domains),
        names=(page.name, *(str(d.get("name") or "") for d in deals), *(p.name for p in people)),
    )
    items = _listed_items(reads, touch)
    touch = replace(touch, items=frozenset(item.id for item in items))
    return (
        CompanyGround(
            page=_facts(page),
            deals=tuple(_deal(deal) for deal in deals[: CAPS["deals"].count]),
            people=tuple(_facts(person) for person in people[: CAPS["people"].count]),
            open_items=tuple(item_line(item, reads) for item in items),
            promises=_their_promises(reads, [page.name, *(p.name for p in people)]),
            prepared=tuple(_waiting_on_the_user(reads, touch)),
            last_meeting=_last_with(reads, touch),
            next_meeting=_next_with(reads, touch),
            under_way=_under_way_with(reads, touch),
        ),
        touch,
    )


def _deal(deal: dict[str, Any]) -> DealFact:
    amount = deal.get("amount")
    money = (
        f"{amount:,.0f} {deal.get('currency') or ''}".strip()
        if isinstance(amount, int | float) and not isinstance(amount, bool)
        else ""
    )
    return DealFact(
        name=str(deal.get("name") or ""),
        stage=str(deal.get("stage") or ""),
        amount=money,
        close=str(deal.get("close") or ""),
        next_step=str(deal.get("next_step") or ""),
    )


def _held_with(reads: Reads, touch: Touch) -> list[Held]:
    return sorted((h for h in reads.calendar if touch.meets(h.guests)), key=lambda h: h.start)


def _next_with(reads: Reads, touch: Touch) -> str:
    coming = [h for h in _held_with(reads, touch) if h.start > reads.now]
    return meeting_line(coming[0], reads) if coming else ""


def _last_with(reads: Reads, touch: Touch) -> str:
    """The last meeting with them that has ended, or ""."""
    held = sorted((h for h in _held_with(reads, touch) if h.end <= reads.now), key=lambda h: h.end)
    return meeting_line(held[-1], reads) if held else ""


def _under_way_with(reads: Reads, touch: Touch) -> str:
    """A meeting with them under way now, or ""."""
    going = [h for h in _held_with(reads, touch) if h.start <= reads.now < h.end]
    return meeting_line(going[-1], reads) if going else ""


def _their_promises(reads: Reads, names: Sequence[str]) -> tuple[PromiseFact, ...]:
    """The promises made to or by one of `names` (a whole name, or a first name when the promise
    names one word) in any call recorded in the last `PROMISES_BACK_DAYS`, whether or not they
    were on it, newest call first, each where it stands, as many as the part sends."""
    since = reads.now - timedelta(days=PROMISES_BACK_DAYS)
    recorded = write_ups.written_up(reads.database)
    calls = sorted(
        (h for h in reads.calendar if h.id in recorded and since <= h.start <= reads.now),
        key=lambda h: h.start,
        reverse=True,
    )
    found: list[PromiseFact] = []
    for held in calls:
        parts = write_ups.of_meeting(reads.database, held.id)
        said_on = f"{held.start.astimezone(reads.zone):%A %d %B %Y}"
        for promise in parts.promises if parts else []:
            if len(found) == CAPS["promises"].count:
                return tuple(found)
            if _is_one_of(promise.who, names):
                found.append(_promise(reads, promise, said_on, held))
    return tuple(found)


def _document_ground(
    reads: Reads, identity: str, lines: Sequence[str]
) -> tuple[DocumentGround, Touch] | None:
    found = written_documents.find(reads.database, identity, reads.zone)
    if found is None:
        return None
    held = next((h for h in reads.calendar if h.id == found.meeting_id), None)
    kind = _KIND_WORDS.get(found.kind, "document")
    if held is not None:
        pages = [_page_of(guest) for guest in held.guests]
        people = _people(held.guests, pages)
        touch = Touch(
            addresses=frozenset(held.guests),
            names=tuple(page.name for page in pages if page),
            meetings=frozenset({held.id}),
            documents=frozenset({identity}),
            whole=True,
        )
        title = held.snapshot.get("title") or "Untitled meeting"
        start = held.start.astimezone(reads.zone)
        end = f" to {clock(held.end.astimezone(reads.zone))}" if held.end > held.start else ""
        meeting = f"{title} ({start:%A %d %B}, {clock(start)}{end}; {_state(held, reads.now)})"
    else:
        named = _named_in(lines)
        people = tuple(map(_facts, named))
        touch = replace(_touch_of(named), documents=frozenset({identity}))
        meeting = ""
    return (
        DocumentGround(
            kind=kind,
            title=found.title,
            meeting=meeting,
            people=people,
            prepared=(
                f"This page itself, the {kind}: {found.title}",
                *_waiting_on_the_user(reads, touch),
            ),
        ),
        touch,
    )


def _page_of(address: str) -> IndexedPage | None:
    path = rolodex_pages.page_for_handle(address)
    return rolodex_pages.indexed(path) if path else None


def _people(
    addresses: Sequence[str], pages: Sequence[IndexedPage | None]
) -> tuple[PersonFacts, ...]:
    """Each address's Rolodex facts, or the address alone when no page holds it."""
    return tuple(
        _facts(page) if page else PersonFacts(name=address, kind="person")
        for address, page in list(zip(addresses, pages, strict=True))[: CAPS["people"].count]
    )


def _named_in(lines: Sequence[str]) -> list[IndexedPage]:
    """The person and company pages whose whole names the lines hold, a company's also by one of
    its deals' names ("Brightwell renewal")."""
    words = "\n".join(lines)
    if not words.strip():
        return []
    named = [
        page
        for page in rolodex_pages.listed()
        if page.kind in ("person", "company")
        and any(len(name) >= _NAME_CHARS and _said(name).search(words) for name in _names_of(page))
    ]
    return named[: CAPS["people"].count]


def _names_of(page: IndexedPage) -> list[str]:
    deals = cast(list[dict[str, Any]], page.top.get("deals") or [])
    return [page.name, *(str(deal.get("name") or "") for deal in deals)]


def _touch_of(pages: Sequence[IndexedPage]) -> Touch:
    """What touches any of `pages`: a person's handles and name; a company's domains and names,
    and its people's."""
    every = [
        *pages,
        *(
            person
            for page in pages
            if page.kind == "company"
            for person in rolodex_people.company_people(page)
        ),
    ]
    return Touch(
        addresses=frozenset(h for page in every for h in _handles(page)),
        domains=frozenset(
            str(d).lower()
            for page in pages
            for d in cast(list[object], page.top.get("domains") or [])
        ),
        names=tuple(name for page in every for name in _names_of(page)),
    )


def _handles(page: IndexedPage) -> set[str]:
    return {str(h).lower() for h in cast(list[object], page.top.get("handles") or [])}


def _facts(page: IndexedPage) -> PersonFacts:
    top = page.top
    company = top.get("company")
    company_name = ""
    if isinstance(company, str) and company:
        found = rolodex_pages.indexed(f"{company}.md")
        company_name = found.name if found else company.rsplit("/", 1)[-1]
    role = ", ".join(
        str(part) for part in (top.get("title"), company_name, top.get("industry")) if part
    )
    owes = [
        f"{'you owe' if owed.get('who') == 'user' else 'they owe'}: {owed.get('what', '')}"
        + (f" (due {owed['due']})" if owed.get("due") else "")
        # The index holds only pages whose top block passed the check, which shapes each owed.
        for owed in cast(list[dict[str, Any]], top.get("owes") or [])
    ]
    return PersonFacts(
        name=page.name,
        kind=page.kind,
        role=role,
        relationship="colleague" if top.get("colleague") else str(top.get("relationship") or ""),
        last_touch=str(top.get("last_touch") or ""),
        waiting_on_user=bool(top.get("waiting_on_user")),
        left_out=bool(top.get("left_out")),
        owes=tuple(owes),
        **_overview(page),
    )


def _overview(page: IndexedPage) -> dict[str, str]:
    """The page's overview in words, when it was written from the words the page has now, and
    those words' fingerprint."""
    found = rolodex_pages.read(page.path)
    if found is None:
        return {}
    words = fingerprint(words_of(found.text))
    overview = fresh(found.text, page.top)
    if overview is None or overview.says_nothing:
        return {"words": words}
    standing = [f"{p.text.rstrip('.')}{_MOVES[p.move]}." for p in overview.standing]
    said = [overview.who, *standing, f"Next: {overview.next}" if overview.next else ""]
    return {"overview": " ".join(part for part in said if part), "words": words}
