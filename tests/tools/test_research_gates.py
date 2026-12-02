"""Each public research tool stays gated on its source by name, never by a name's prefix: a
Profile switch for Hacker News and Polymarket, the user's connection (with its ScrapeCreators
product on) for the rest, rechecked at each provider request. Atlas's own paid lookups stay
withheld from a Subagent outside a paid quote the same way."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas import config
from atlas.authority import AuthorityChanged
from atlas.memory.store import MemoryStore
from atlas.store.connections import save_connection, save_settings
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, namespace_of, registered_names
from atlas.tools.research_and_lookups import ATLAS_LOOKUPS, RESEARCH_SOURCES
from atlas.tools.research_authority import check_dispatch

# The research namespace's tools that read no gated source: the user's own feeds and the web.
_UNGATED = frozenset({"ReadFeed", "WebSearch", "WebFetch"})
# The connection each connected source's tools reach, and the product it must have switched on.
_REACHED = {
    "youtube": ("youtube", None),
    "youtube_transcripts": ("scrapecreators", "youtube_transcripts"),
    "x_official": ("x_official", None),
    "xquik": ("xquik", None),
    "tiktok": ("scrapecreators", "tiktok"),
    "linkedin": ("scrapecreators", "linkedin"),
}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        yield opened


def _context(database: sqlite3.Connection) -> ToolContext:
    return ToolContext("research-gates", MemoryStore(), database)


def test_every_research_tool_is_gated_on_a_source_by_its_name() -> None:
    research = {name for name in registered_names() if namespace_of(name) == "research"}

    assert research - _UNGATED == set(RESEARCH_SOURCES)


@pytest.mark.parametrize(
    "name", sorted(n for n, s in RESEARCH_SOURCES.items() if s in {"hacker_news", "polymarket"})
)
def test_a_switched_off_public_source_refuses_each_of_its_tools(
    name: str, database: sqlite3.Connection
) -> None:
    source = RESEARCH_SOURCES[name]
    config.save_public_research(source, False)

    with pytest.raises(AuthorityChanged, match="disabled"):
        check_dispatch(name, {}, _context(database))

    config.save_public_research(source, True)
    check_dispatch(name, {}, _context(database))


@pytest.mark.parametrize("name", sorted(n for n, s in RESEARCH_SOURCES.items() if s in _REACHED))
def test_each_connected_research_tool_needs_its_connection_and_product(
    name: str, database: sqlite3.Connection
) -> None:
    provider, product = _REACHED[RESEARCH_SOURCES[name]]

    with pytest.raises(AuthorityChanged, match="connection"):
        check_dispatch(name, {}, _context(database))

    connection = save_connection(
        database, provider=provider, address="maya", name="Maya", scopes=(), now=1
    )
    if product is not None:
        with pytest.raises(AuthorityChanged, match="connection"):
            check_dispatch(name, {}, _context(database))
        save_settings(database, connection.id, {product: "yes"})
        database.commit()
    check_dispatch(name, {}, _context(database))
    with pytest.raises(AuthorityChanged, match="connection"):
        check_dispatch(name, {"connection": "someone-else"}, _context(database))


@pytest.mark.parametrize("name", ["SearchReddit", "ReadRedditPost", "ListSubredditPosts"])
def test_each_reddit_tool_needs_reddits_reviewed_access(
    name: str, database: sqlite3.Connection
) -> None:
    with pytest.raises(ValueError, match="Reddit commercial access"):
        check_dispatch(name, {}, _context(database))


def test_every_paid_lookup_is_withheld_from_an_unpaid_subagent() -> None:
    data = {name for name in registered_names() if namespace_of(name) == "atlas-data"}
    finders = {"FindProspectCompanies", "FindProspects", "FindProspectEmails", "FindProspectPhones"}

    assert data | finders == ATLAS_LOOKUPS
