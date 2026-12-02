"""Asking the run's cloud computer: an ask only a whole cloud computer answers (its commands,
files, repositories, feeds and coding jobs) is never sent to Atlas's Chrome, which only browses,
but refused in words; a browser ask reaches it with no storage or move-in first."""

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.cloud_computer_asks import ask_cloud_computer, ask_whole_cloud_computer
from atlas.tools.no_cloud_computer import NO_WHOLE_CLOUD_COMPUTER
from atlas.tools.registry import ToolContext
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        yield opened


def _context(database: sqlite3.Connection, fake: FakeCloudComputer) -> ToolContext:
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    return ToolContext(
        "atlas-chrome-asks", MemoryStore(), database, cloud_computer=client, trigger="chat"
    )


def test_an_ask_of_the_cloud_computers_files_never_reaches_atlas_chrome(
    database: sqlite3.Connection,
) -> None:
    name_atlas_chrome()
    fake = FakeCloudComputer()

    with pytest.raises(CloudComputerError, match="only browses") as refused:
        asyncio.run(
            ask_whole_cloud_computer(
                _context(database, fake),
                lambda computer, asker: computer.read_file("notes.txt", asker=asker),
            )
        )

    assert str(refused.value) == NO_WHOLE_CLOUD_COMPUTER
    assert fake.requests == []


def test_a_browser_ask_reaches_atlas_chrome_with_nothing_asked_first(
    database: sqlite3.Connection,
) -> None:
    name_atlas_chrome()
    fake = FakeCloudComputer()
    fake.page("https://acme.com", title="Acme", snapshot="Acme")

    page = asyncio.run(
        ask_cloud_computer(
            _context(database, fake),
            lambda computer, asker: computer.navigate("https://acme.com", asker),
        )
    )

    assert page.title == "Acme"
    assert [r.path for r in fake.requests] == ["/browser/navigate"]


def test_a_whole_cloud_computer_answers_an_ask_of_its_files(
    database: sqlite3.Connection,
) -> None:
    name_cloud_computer()
    fake = FakeCloudComputer()
    fake.file("work/notes.txt", b"Acme renews in March.")

    content = asyncio.run(
        ask_whole_cloud_computer(
            _context(database, fake),
            lambda computer, asker: computer.read_file("work/notes.txt", asker=asker),
        )
    )

    assert content == b"Acme renews in March."
