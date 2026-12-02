"""SendToUser's info cards by id, at the tool's interface: what a send listing ids is refused for,
as Grok Bot's `resolveRenderCards` and `renderCardMessageBody` refuse it
(docs/adr/2026-11-07-info-cards-show-by-id.md)."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import sessions
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall
from atlas.tools import info_card_ids
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.send_to_user import send_to_user

_STORIES = [
    ("Acme raises $40M Series C", "https://news.ycombinator.com/item?id=1"),
    ("Globex opens a Berlin office", "https://news.ycombinator.com/item?id=2"),
    ("Initech ships its new API", "https://news.ycombinator.com/item?id=3"),
    ("Umbrella hires a new CRO", "https://news.ycombinator.com/item?id=4"),
    ("Hooli cuts prices", "https://news.ycombinator.com/item?id=5"),
    ("Soylent buys Vandelay", "https://news.ycombinator.com/item?id=6"),
]


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        sessions.create_session(connection, "s-1", source="chat", model="m", now=1.0)
        sessions.add_message(connection, "s-1", Message("user", "Any news?"), now=1.0)
        found = ToolCall("find", "SearchHackerNews", json.dumps({"query": "news"}))
        sessions.add_message(
            connection, "s-1", Message("assistant", "", tool_calls=[found]), now=2.0
        )
        yield connection


def _chat(database: sqlite3.Connection, call_id: str) -> ToolContext:
    return ToolContext(
        "s-1",
        MemoryStore(),
        database,
        trigger="chat",
        tool_call_id=call_id,
        offered=frozenset({"SendToUser", "SearchHackerNews"}),
    )


def _found(database: sqlite3.Connection) -> list[str]:
    """The card ids the search gave, one a story."""
    context = _chat(database, "find")
    ids = [
        info_card_ids.headline(
            context, title=title, source="Hacker News", url=url, published_at=None
        )
        for title, url in _STORIES
    ]
    return [card_id for card_id in ids if card_id]


def _send(database: sqlite3.Connection, args: JsonObject, call_id: str = "send") -> JsonObject:
    return json.loads(asyncio.run(send_to_user(args, _chat(database, call_id))))


def test_a_card_shows_once_a_turn(database: sqlite3.Connection) -> None:
    first, *_ = _found(database)

    assert _send(database, {"content": "Acme raised.", "cards": [first.lower()]}) == {"sent": True}
    again = _send(database, {"content": "Here it is again.", "cards": [first]}, "again")

    assert again["error"].startswith(f'The card "{first}" was already shown')


def test_a_send_lists_at_most_five_cards(database: sqlite3.Connection) -> None:
    ids = _found(database)

    refused = _send(database, {"content": "Six stories.", "cards": ids})

    assert "at most 5 card ids" in refused["error"]
    assert _send(database, {"content": "Five stories.", "cards": ids[:5]}) == {"sent": True}


@pytest.mark.parametrize(
    "lead",
    [
        # Three or more of the cards' names.
        "Acme raises $40M Series C, Globex opens a Berlin office and Initech ships its new API.",
        # A list line naming one.
        "Worth a look:\n- Acme raises $40M Series C",
        # A card's link.
        "Acme raised (https://news.ycombinator.com/item?id=1).",
    ],
)
def test_words_that_restate_the_cards_are_refused(database: sqlite3.Connection, lead: str) -> None:
    ids = _found(database)[:3]

    refused = _send(database, {"content": lead, "cards": ids})

    assert "restates what a card in cards already shows" in refused["error"]


def test_two_names_in_a_sentence_on_what_matters_are_fine(database: sqlite3.Connection) -> None:
    ids = _found(database)[:3]
    lead = "Acme raises $40M Series C matters most; Globex opens a Berlin office is minor."

    assert _send(database, {"content": lead, "cards": ids}) == {"sent": True}


def test_no_card_is_given_where_nobody_is_shown_cards(database: sqlite3.Connection) -> None:
    alone = replace(_chat(database, "find"), offered=frozenset({"SearchHackerNews"}))

    assert (
        info_card_ids.headline(
            alone, title="Acme", source="Hacker News", url=_STORIES[0][1], published_at=None
        )
        is None
    )


def test_a_story_with_no_web_page_gets_no_card_and_the_rest_still_do(
    database: sqlite3.Connection,
) -> None:
    items: list[object] = [
        {"title": "Acme", "url": "javascript:alert(1)"},
        {"title": "Globex", "url": "https://news.ycombinator.com/item?id=2"},
    ]

    gave = info_card_ids.offer_headlines(
        _chat(database, "find"),
        items,
        lambda _item: "Hacker News",
        lambda item: (item["title"], item["url"], None),
    )

    assert gave
    assert [("card" in item) for item in items if isinstance(item, dict)] == [False, True]


def _later_turns(database: sqlite3.Connection, count: int) -> None:
    """`count` more turns of the chat: each the user's message and Atlas's reply."""
    for turn in range(count):
        at = 10.0 + turn
        sessions.add_message(database, "s-1", Message("user", f"And {turn}?"), now=at)
        sessions.add_message(database, "s-1", Message("assistant", "Noted."), now=at)


def test_a_card_from_an_earlier_turn_of_the_chat_still_shows(
    database: sqlite3.Connection,
) -> None:
    first, *_ = _found(database)
    _later_turns(database, 12)

    assert _send(database, {"content": "That launch.", "cards": [first]}) == {"sent": True}


def test_a_card_from_more_than_twelve_turns_back_is_refused(
    database: sqlite3.Connection,
) -> None:
    first, *_ = _found(database)
    _later_turns(database, 13)

    refused = _send(database, {"content": "That launch.", "cards": [first]})

    assert refused["error"].startswith(f'cards lists "{first}", which no tool result gave')
    assert "call the tool again" in refused["error"]


def test_a_card_shown_on_an_earlier_turn_is_not_shown_again(
    database: sqlite3.Connection,
) -> None:
    first, *_ = _found(database)
    assert _send(database, {"content": "Acme raised.", "cards": [first]}) == {"sent": True}
    _later_turns(database, 1)

    again = _send(database, {"content": "Here it is again.", "cards": [first]}, "again")

    assert again["error"].startswith(f'The card "{first}" was already shown')
