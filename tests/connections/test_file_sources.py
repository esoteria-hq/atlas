"""File sources through their entry points: a file named in the file shape is pinned with what a
card shows and fetched as it was pinned, for private work at once; a shape naming no file or
several, and a message file of another session, are refused in the model's words; a card's files
are weighed as far as their sizes are known before it, and fetched together after Send."""

import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest

from atlas.connections import file_sources
from atlas.connections.file_sources import MB, Asking, Refused
from atlas.connections.reach import Using
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.store import message_files, published_files
from atlas.store.db import connect

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 10, 13, 9, 0, tzinfo=UTC)
NOTES = b"Acme renews in March."


def sent_in(using: Using, session_id: str, name: str, content: bytes) -> str:
    """A file the rep sent in `session_id`, wholly arrived."""
    database = using.database
    file = message_files.start(database, session_id, name, "text/plain", len(content), now=0)
    message_files.write(database, file.id, 0, content)
    message_files.finish(database, file.id, hashlib.sha256(content).hexdigest())
    return file.id


@pytest.fixture
def using() -> Iterator[Using]:
    database = connect()
    yield Using(database, Providers(), lambda: NOW)
    database.close()


async def test_a_file_the_rep_sent_is_read_now_in_its_own_chat(using: Using) -> None:
    notes = sent_in(using, "chat-1", "notes.txt", NOTES)

    found = await file_sources.bytes_now({"message_file_id": notes}, Asking(using, "chat-1"))

    assert (found.name, found.mime_type, found.content) == ("notes.txt", "text/plain", NOTES)


async def test_a_file_sent_in_another_chat_is_refused(using: Using) -> None:
    notes = sent_in(using, "chat-1", "notes.txt", NOTES)

    with pytest.raises(Refused, match="was sent in this chat"):
        await file_sources.pin({"message_file_id": notes}, Asking(using, "chat-2"))


@pytest.mark.parametrize("named", [{}, {"message_file_id": "mf_1", "path": "work/notes.txt"}])
async def test_a_shape_naming_no_file_or_several_is_refused(
    using: Using, named: dict[str, Any]
) -> None:
    with pytest.raises(Refused) as refused:
        await file_sources.pin(named, Asking(using, "chat-1"))

    assert str(refused.value) == file_sources.ONE_FILE


async def test_a_file_atlas_made_and_no_longer_keeps_is_gone(using: Using) -> None:
    made = published_files.publish(
        using.database,
        task_id="task-1",
        session_id="chat-1",
        name="Acme proposal.pdf",
        content=b"%PDF-1.7",
        digest=hashlib.sha256(b"%PDF-1.7").hexdigest(),
        now=0,
    )
    entry = await file_sources.pin({"published_id": made.id}, Asking(using, "chat-2"))
    published_files.delete(using.database, made.id)

    with pytest.raises(ProviderError) as gone:
        await file_sources.fetch(entry, using)

    assert str(gone.value) == "Acme proposal.pdf is gone: Atlas no longer keeps it."


@pytest.mark.parametrize(
    "name, media_type",
    [
        # The common table makes a .ts a video stream; Atlas reads it as TypeScript.
        ("app.ts", "text/plain"),
        ("deals.csv", "text/csv"),
        ("call.webm", "video/webm"),
        ("deck.pdf", "application/pdf"),
        ("photo.heic", "image/heic"),
        ("archive.unknownending", "application/octet-stream"),
    ],
    ids=["typescript", "csv", "webm", "pdf", "heic", "unknown"],
)
def test_a_file_named_only_by_its_name_goes_as_the_type_atlas_reads_it_as(
    name: str, media_type: str
) -> None:
    assert file_sources.guessed(name) == media_type


async def test_a_file_over_the_most_is_refused_before_it_is_fetched(using: Using) -> None:
    notes = sent_in(using, "chat-1", "notes.txt", NOTES)

    with pytest.raises(Refused, match="more than the 0 MB Atlas takes here"):
        await file_sources.bytes_now(
            {"message_file_id": notes}, Asking(using, "chat-1"), most_bytes=1
        )


def test_pinned_files_over_a_cards_most_say_what_they_come_to_as_far_as_sizes_are_known() -> None:
    # A Doc's PDF has no size until it is made, after Approve.
    entries: list[dict[str, Any]] = [{"size": 3 * MB}, {"size": None}, {"size": 2 * MB}]

    assert file_sources.total_over(entries, 4 * MB) == "5 MB"
    assert file_sources.total_over(entries, 5 * MB) is None


async def pinned(using: Using, name: str, content: bytes) -> dict[str, Any]:
    """A file the rep sent in chat-1, pinned as a card keeps it."""
    file_id = sent_in(using, "chat-1", name, content)
    return await file_sources.pin({"message_file_id": file_id}, Asking(using, "chat-1"))


async def test_every_file_a_card_sends_is_fetched_in_its_order(using: Using) -> None:
    entries = [await pinned(using, "b.txt", b"More."), await pinned(using, "a.txt", NOTES)]

    fetched = await file_sources.fetch_all(
        entries, using, most_bytes=MB, too_big="Too big.", nothing="Nothing was sent."
    )

    assert [(file.name, file.content) for file in fetched] == [
        ("b.txt", b"More."),
        ("a.txt", NOTES),
    ]


async def test_a_cards_files_once_fetched_over_its_most_send_nothing(using: Using) -> None:
    entries = [await pinned(using, "a.txt", NOTES)]

    with pytest.raises(ProviderError) as refused:
        await file_sources.fetch_all(
            entries, using, most_bytes=1, too_big="Too big. Nothing was sent.", nothing="-"
        )

    assert str(refused.value) == "Too big. Nothing was sent."


async def test_a_gone_file_among_a_cards_says_which_and_that_nothing_went(using: Using) -> None:
    made = published_files.publish(
        using.database,
        task_id="task-1",
        session_id="chat-1",
        name="Acme proposal.pdf",
        content=b"%PDF-1.7",
        digest=hashlib.sha256(b"%PDF-1.7").hexdigest(),
        now=0,
    )
    entry = await file_sources.pin({"published_id": made.id}, Asking(using, "chat-1"))
    published_files.delete(using.database, made.id)

    with pytest.raises(ProviderError) as gone:
        await file_sources.fetch_all(
            [entry], using, most_bytes=MB, too_big="-", nothing="Nothing was shared."
        )

    assert str(gone.value) == (
        "Acme proposal.pdf is gone: Atlas no longer keeps it. Nothing was shared."
    )
