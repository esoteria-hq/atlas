"""What Atlas suggests the user ask on a page, in the user's words: up to three asks, each a short
label said over the window, the whole question it asks and the page-ask icon it leads with; and
those Atlas wrote for a page, kept by the page's key until what it shows changes. No network and
no model."""

import json
import sqlite3
from dataclasses import asdict, dataclass
from typing import Literal, cast, get_args

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step

# The page-ask icons a suggestion may lead with (desktop `components/icon.tsx`).
type SuggestionIcon = Literal[
    "chat",
    "mail",
    "people",
    "cal",
    "clock",
    "flag",
    "check",
    "target",
    "research",
    "search",
    "doc",
    "file",
    "trend",
    "list",
]
ICONS = cast(tuple[SuggestionIcon, ...], get_args(SuggestionIcon.__value__))
MOST = 3
# A label is said over the window and drawn in a line of suggestions (desktop `CHIP_CHARS`).
LABEL_CHARS = 40
_ASK_CHARS = 500
# Kept suggestions older than this are cleared as new ones are kept.
_KEPT_FOR = 30 * 86400
# A card's own words: said over the window, a say phrase with the same words would beat the lit
# card's verb (GLOSSARY: Say phrase), so no suggestion is labelled one.
_CARD_WORDS = frozenset(
    {
        "yes",
        "no",
        "ok",
        "okay",
        "sure",
        "approve",
        "approve it",
        "send",
        "send it",
        "do it",
        "go",
        "go ahead",
        "confirm",
        "not now",
        "skip",
        "next",
        "dismiss",
        "cancel",
        "stop",
        "undo",
    }
)


@dataclass(frozen=True)
class Suggestion:
    icon: SuggestionIcon
    label: str
    ask: str


def suggestions(answer: object, most: int = MOST) -> list[Suggestion]:
    """The asks in a model's answer that can be shown: each with a label and a question, its
    label cut to one short line, an icon outside the set read as a question, each once by its
    words and by its label, none labelled with a card's own word; `most` at most."""
    kept: list[Suggestion] = []
    seen: set[str] = set()
    for item in cast(list[object], answer) if isinstance(answer, list) else []:
        if len(kept) == most:
            break
        if not isinstance(item, dict):
            continue
        fields = cast(dict[str, object], item)
        label = " ".join(str(fields.get("label") or "").split())
        ask = " ".join(str(fields.get("ask") or "").split())
        if not label or not ask or len(ask) > _ASK_CHARS:
            continue
        label = cut_label(label, LABEL_CHARS)
        spoken, asked = said(label), said(ask)
        if spoken in _CARD_WORDS or spoken in seen or asked in seen:
            continue
        seen.update((spoken, asked))
        kept.append(Suggestion(icon_of(fields.get("icon")), label, ask))
    return kept


def cut_label(words: str, chars: int) -> str:
    """`words` within `chars`, an ellipsis included: cut after the last whole word that fits, as a
    label is said aloud as shown (live 2026-11-25 "Compare tightened NDA with 5 May agreem…"); a
    word so long the whole words before it would leave the line half empty ("A…") is cut where it
    must be."""
    if len(words) <= chars:
        return words
    room = words[: chars - 1]
    whole = room.rsplit(" ", 1)[0] if " " in room and words[chars - 1] != " " else room
    return f"{(whole if len(whole) * 2 >= len(room) else room).rstrip()}…"


def is_card_word(words: str) -> bool:
    """Whether `words`, said, are a card's own word, which no suggestion may be."""
    return said(words) in _CARD_WORDS


def said(words: str) -> str:
    """Words as they are said: no case, no punctuation."""
    return " ".join("".join(c for c in words.casefold() if c.isalnum() or c.isspace()).split())


def icon_of(named: object) -> SuggestionIcon:
    """The icon named when it is one of the set; a question's otherwise."""
    for icon in ICONS:
        if icon == named:
            return icon
    return "chat"


def as_json(asks: list[Suggestion]) -> str:
    return json.dumps([asdict(ask) for ask in asks])


def from_json(text: str | None) -> list[Suggestion]:
    return suggestions(json.loads(text or "[]"))


def kept(database: sqlite3.Connection, key: str) -> list[Suggestion] | None:
    """What Atlas suggested for the page `key` names; None when it hasn't yet."""
    row = database.execute("SELECT asks FROM page_suggestions WHERE key = ?", (key,)).fetchone()
    return from_json(row[0]) if row else None


def kept_after(database: sqlite3.Connection, key: str, after: float) -> list[Suggestion] | None:
    """What Atlas suggested for the page `key` names after `after`; None when it hasn't."""
    row = database.execute(
        "SELECT asks FROM page_suggestions WHERE key = ? AND created_at > ?", (key, after)
    ).fetchone()
    return from_json(row[0]) if row else None


def keep(database: sqlite3.Connection, key: str, asks: list[Suggestion], *, now: float) -> None:
    """Keep what Atlas suggested for the page, clearing what was kept long ago."""
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO page_suggestions (key, asks, created_at) VALUES (?, ?, ?)",
            (key, as_json(asks), now),
        )
        database.execute("DELETE FROM page_suggestions WHERE created_at < ?", (now - _KEPT_FOR,))


def forget_all(database: sqlite3.Connection) -> None:
    """Forget every page's suggestions, which name the people the page shows: the user's Forget
    everything. A page asks again on its next visit."""
    with transaction(database):
        database.execute("DELETE FROM page_suggestions")


FORGETTING = (
    Step(
        "page suggestions",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_all(forgetting.database),
    ),
)
