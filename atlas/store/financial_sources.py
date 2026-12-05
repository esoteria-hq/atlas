"""Where a card's money came from, under How?'s From, named the way the user knows each source."""

import json
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from atlas.card_kinds import CardKind
from atlas.source_refs import read_sources
from atlas.store import rolodex_pages, rolodex_people
from atlas.store.card_recipients import reach
from atlas.store.financial_models import FORGOTTEN_QUOTE, Assessment
from atlas.store.financial_words import in_words, named_in, recorded
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_top_block import is_page_path, split_page
from atlas.tool_names import current_name


@dataclass(frozen=True)
class Source:
    """`place` is where a thing named in its fields is ("your Rolodex"); None when its name stands
    alone."""

    name: str
    place: str | None = None


_THIS_CARD = Source("This card")
_GIVEN = {
    "context": Source("The work behind this card"),
    "user": Source("You said"),
    "profile": Source("What Atlas knows about you"),
}
_CARDS: dict[CardKind, str] = {
    "email.send": "Your email",
    "imessage.send": "Your text",
    "calendar.change": "Your invite",
    "slack.send": "Your Slack message",
    "crm.change": "Your CRM change",
}
_TOPICS: dict[CardKind, tuple[str, str]] = {
    "email.send": ("about", "subject"),
    "calendar.change": ("for", "title"),
}
_ROLODEX = "your Rolodex"
_PLACES = {
    "ReadRolodexIndex": _ROLODEX,
    "SearchRolodex": _ROLODEX,
    "ReadRolodexFile": _ROLODEX,
    "ListRolodexLinks": _ROLODEX,
    "FindRolodexRoutes": _ROLODEX,
    "SearchEmailThreads": "your email",
    "ReadEmailThread": "your email",
    "ListCalendarEvents": "your calendar",
    "SearchConnectedFiles": "your files",
    "ReadConnectedFile": "your files",
    "FindContacts": "your contacts",
    "SearchSlack": "Slack",
    "ReadSlackConversation": "Slack",
    "SearchLinear": "Linear",
    "ReadLinearProject": "Linear",
    "ListLinearComments": "Linear",
    "ReadLinearIssue": "Linear",
    "SearchNotion": "Notion",
    "ReadNotionPage": "Notion",
    "ListNotionBlocks": "Notion",
    "FindNotionRows": "Notion",
    "WebSearch": "the web",
    "WebFetch": "the web",
    "ReadLinkedInProfile": "LinkedIn",
    "ReadLinkedInCompany": "LinkedIn",
    "SearchPastChats": "your past chats",
    "ReadTranscript": "your past chats",
    "SearchFinancialFindings": "Atlas's earlier money checks",
    "MacReadNotes": "your Notes",
    "SearchObsidian": "your Obsidian notes",
    "ReadObsidianNote": "your Obsidian notes",
}
_RESEARCH = "Atlas's research"
_NOTE_CHARS = 60


def named(
    database: sqlite3.Connection, read: Sequence[tuple[str | None, Assessment, str | None]]
) -> list[dict[str, Source]]:
    """Each source each of these assessments cites, in `read`'s order, read with a few queries and
    one opening of the Rolodex however many there are."""
    with rolodex_pages.one_read():
        return _named(database, read)


def _named(
    database: sqlite3.Connection, read: Sequence[tuple[str | None, Assessment, str | None]]
) -> list[dict[str, Source]]:
    sessions = sorted({session for session, _, _ in read if session})
    calls = sorted(
        {e.source for _, assessment, _ in read for e in assessment.evidence} - {"card", *_GIVEN}
    )
    seeds = dict(
        database.execute(
            f"SELECT session_id,seed FROM financial_cards WHERE session_id IN ({_marks(sessions)})",
            sessions,
        ).fetchall()
    )
    rows = database.execute(
        "SELECT session_id,call_id,refs,"
        "CASE WHEN json_valid(content) THEN json_extract(content,'$.path') END,"
        "CASE WHEN json_valid(content) THEN substr(json_extract(content,'$.text'),1,2000) END "
        # `+` keeps SQLite off call_id's index, so it reads each session's rows alone.
        f"FROM financial_evidence WHERE session_id IN ({_marks(sessions)}) "
        f"AND +call_id IN ({_marks(calls)})",
        (*sessions, *calls),
    ).fetchall()
    pages = rolodex_pages.indexed_at(
        {path for *_, path, _ in rows if isinstance(path, str) and is_page_path(path)}
    )
    steps = {
        (session, call): _call(refs, path, text, pages) for session, call, refs, path, text in rows
    }
    return [
        {
            "card": _card(seed or seeds.get(session)),
            **_GIVEN,
            **{
                e.source: steps.get((session, e.source), Source(_RESEARCH))
                for e in assessment.evidence
                if e.source in calls
            },
        }
        for session, assessment, seed in read
    ]


def cited(assessment: Assessment, names: dict[str, Source]) -> list[str]:
    """From's entries in the order the assessment cites them, each once; the card is one source,
    named once for what it is."""
    entries: list[tuple[str, str]] = []
    for evidence in assessment.evidence:
        source = names.get(evidence.source, Source(_RESEARCH))
        if evidence.quote == FORGOTTEN_QUOTE or evidence.source == "card":
            entries.append((source.name, ""))
        elif record := recorded(evidence.quote):
            entries.append(record)
        elif source.place and (thing := named_in(evidence.quote)):
            entries.append((f"{thing[:1].upper()}{thing[1:]} in {source.place}", ""))
        else:
            entries.append((source.name, in_words(evidence.quote)))
    worded = {name for name, said in entries if said}
    shown = [_entry(name, said) for name, said in entries if said or name not in worded]
    return list(dict.fromkeys(shown))


def _entry(name: str, said: str) -> str:
    if not said:
        return name
    return said if said.startswith(name) else f"{name}: {said}"


def _card(seed: str | None) -> Source:
    try:
        card = json.loads(seed) if seed else None
    except ValueError:
        return _THIS_CARD
    if not isinstance(card, dict):
        return _THIS_CARD
    fields = cast(dict[str, Any], card)
    kind, payload = fields.get("kind"), fields.get("payload")
    noun = _CARDS.get(cast(CardKind, kind)) if isinstance(kind, str) else None
    if noun is None or not isinstance(payload, dict):
        titled = in_words(str(fields.get("summary") or fields.get("title") or ""))
        return Source(f"{_THIS_CARD.name}: {titled}" if titled else _THIS_CARD.name)
    shown = cast(dict[str, Any], payload)
    reached = reach(cast(CardKind, kind), shown)
    who = _who(reached.people) if reached.people else reached.place
    named_as = f"{noun} to {who}" if who else noun
    joiner, field = _TOPICS.get(cast(CardKind, kind), ("", ""))
    topic = in_words(str(shown.get(field) or "")) if field else ""
    return Source(f"{named_as} {joiner} {topic}" if topic else named_as)


def _who(people: Iterable[str]) -> str:
    reached = list(dict.fromkeys(people))
    names = rolodex_people.names_of(reached)
    shown = [names.get(each, each) for each in reached]
    if len(shown) <= 2:
        return " and ".join(shown)
    return f"{shown[0]} and {len(shown) - 1} others"


def _call(refs: str | None, path: object, text: object, pages: Mapping[str, IndexedPage]) -> Source:
    sources = read_sources(refs)
    accounts = [" · ".join(filter(None, [ref.provider, ref.account])) for ref in sources]
    if any(accounts):
        named_as = "; ".join(dict.fromkeys(filter(None, accounts)))
        return Source(named_as, named_as)
    tool = current_name(next((ref.tool for ref in sources if ref.tool), ""))
    place = _PLACES.get(tool)
    if place is None:
        return Source(_RESEARCH, _RESEARCH)
    opened = _opened(path, text, pages) if place == _ROLODEX else None
    return Source(f"{opened} in {place}" if opened else f"{place[:1].upper()}{place[1:]}", place)


def _opened(path: object, text: object, pages: Mapping[str, IndexedPage]) -> str | None:
    if not isinstance(path, str):
        return None
    if is_page_path(path):
        page = pages.get(path)
        name = page.name if page else in_words(path.removesuffix(".md"))
        return f"{name}'s page" if name else None
    if path.startswith("raw/") and isinstance(text, str):
        body = split_page(text)[1]
        first = next((line.strip("# \t") for line in body.splitlines() if line.strip("# \t")), "")
        return first[:_NOTE_CHARS] or None
    return None


def _marks(values: Sequence[object]) -> str:
    return ",".join("?" for _ in values)
