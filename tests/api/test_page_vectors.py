"""The engine's fill of Rolodex page vectors (`atlas.api.page_vectors`), and what a Rolodex
search answers while it runs."""

import asyncio
import json
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import closing, suppress
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import numpy as np
import pytest

from atlas import config_embeddings
from atlas.api import page_vectors
from atlas.api.page_vectors import PageVectors
from atlas.embedding_models import LOCAL, OPENAI_PROVIDER, CloudEmbeddingModel, EmbeddingModel
from atlas.store import db, rolodex_pages, search_embeddings
from atlas.store.rolodex_lock import one_change_at_a_time
from atlas.store.rolodex_page_index import PageDocument
from atlas.store.rolodex_pages import Change
from atlas.tools import hybrid_search, rolodex_forgets, rolodex_page_reads
from atlas.tools.registry import ToolContext
from tests.store.test_notifications import card_work
from tests.waits import HANG_GUARD, HOLD_GIVES_UP, quiet_for

type Vectors = np.ndarray[Any, Any]


def _model(name: str = "one") -> CloudEmbeddingModel:
    return CloudEmbeddingModel(
        id=f"openai:{name}",
        name=name,
        provider=OPENAI_PROVIDER,
        model=name,
        dimensions=2,
        floor=0.5,
    )


class Embedder:
    """Stands in for the model: "pricing" and "quote" mean one thing, every other word another."""

    def __init__(self) -> None:
        self.model: EmbeddingModel | None = _model()
        self.chosen = True
        self.batches: list[list[str]] = []
        self.before_answer: Callable[[], object] | None = None
        self.fails = False
        self.refuses = "words no page holds"

    async def embed(self, _model: Any, texts: list[str], *, is_query: bool = False) -> Vectors:
        if not is_query:
            self.batches.append(texts)
            if any(self.refuses in text for text in texts):
                raise ValueError("the embedding provider refused a text")
            if self.fails:
                raise TimeoutError("the embedding provider timed out")
            if self.before_answer is not None:
                self.before_answer()
        await asyncio.sleep(0)
        rows = [[1.0, 0.0] if "pric" in t or "quote" in t else [0.0, 1.0] for t in texts]
        return np.asarray(rows, dtype=np.float32)


@pytest.fixture
def embedder(monkeypatch: pytest.MonkeyPatch) -> Embedder:
    made = Embedder()
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: made.model)
    monkeypatch.setattr(
        config_embeddings, "explicit_embedding_model", lambda: made.model if made.chosen else None
    )
    monkeypatch.setattr(hybrid_search, "_left_to_fill", {})
    monkeypatch.setattr(hybrid_search, "_embed", made.embed)
    monkeypatch.setattr(page_vectors, "CLOUD_BATCH", 4)
    return made


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as connection:
        yield connection


def _fill(database: sqlite3.Connection) -> PageVectors:
    return PageVectors(database, lambda: datetime(2026, 12, 25, tzinfo=UTC))


def _page(slug: str, body: str, *, name: str | None = None) -> str:
    called = name or slug.replace("-", " ").title()
    return (
        f"---\nkind: person\nname: {called}\nupdated: 2026-10-15\n---\n\n# {called}\n\n{body}"
        "\n\nUncertainties: none.\n"
    )


def _add(count: int, body: str = "Runs security reviews.") -> None:
    rolodex_pages.write(
        [Change(f"people/p-{n:02}.md", _page(f"p-{n:02}", body)) for n in range(count)],
        by="test",
        why="import",
    )


def _change(slug: str, text: str | None) -> None:
    page = rolodex_pages.read(f"people/{slug}.md")
    assert page is not None
    rolodex_pages.write(
        [Change(f"people/{slug}.md", text, base=page.version)], by="test", why="edit"
    )


def _saved(database: sqlite3.Connection, model: str = "openai:one") -> dict[str, str]:
    return search_embeddings.rolodex_hashes(database, model)


async def _paths(database: sqlite3.Connection, words: str, limit: int = 10) -> list[str]:
    found = await hybrid_search.hybrid_search_rolodex(database, words, limit=limit)
    return [hit.page.path for hit in found.hits]


@pytest.mark.anyio
async def test_a_search_after_an_import_embeds_no_page_and_answers_by_words(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(hybrid_search.INLINE_TEXTS + 1)

    assert await _paths(database, "P 03") == ["people/p-03.md"]
    assert embedder.batches == []


@pytest.mark.anyio
async def test_the_fill_makes_every_page_findable_by_meaning_and_then_rests(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(20)
    _change("p-07", _page("p-07", "Sent the annual pricing."))
    fill = _fill(database)

    assert await _paths(database, "quote") == []
    await fill.look()

    assert await _paths(database, "quote") == ["people/p-07.md"]
    assert len(_saved(database)) == 20
    assert max(len(batch) for batch in embedder.batches) <= 4
    embedder.batches.clear()
    await fill.look()
    assert embedder.batches == []
    assert fill.wait() == page_vectors.LOOKS_EVERY


@pytest.mark.anyio
async def test_an_edit_is_embedded_by_the_next_look(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(5)
    fill = _fill(database)
    await fill.look()
    embedder.batches.clear()

    _change("p-02", _page("p-02", "Sent the annual pricing."))
    await fill.look()

    assert [len(batch) for batch in embedder.batches] == [1]
    assert await _paths(database, "quote") == ["people/p-02.md"]


@pytest.mark.anyio
async def test_a_page_with_no_vector_yet_keeps_its_place_above_one_that_has_one(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(hybrid_search.INLINE_TEXTS + 2)
    best = _page("pricing-lead", "Pricing pricing pricing.", name="Pricing Lead")
    rolodex_pages.write(
        [
            Change("people/pricing-lead.md", best),
            Change("people/other.md", _page("other", "Runs security. Once asked about pricing.")),
        ],
        by="test",
        why="import",
    )
    model = embedder.model
    assert model is not None
    (other,) = rolodex_pages.documents_at(["people/other.md"])
    digest, pieces = hybrid_search.page_chunks(other)
    hybrid_search.save_page_vectors(
        database,
        model,
        [("people/other.md", digest, pieces)],
        np.asarray([[1.0, 0.0]], dtype=np.float32),
    )

    partly = await _paths(database, "pricing")
    await _fill(database).look()

    assert partly == ["people/pricing-lead.md", "people/other.md"]
    assert await _paths(database, "pricing") == partly


@pytest.mark.anyio
@pytest.mark.parametrize("change", ["edited", "deleted", "renamed", "merged", "forgotten"])
async def test_a_page_changed_while_it_is_embedded_is_not_saved_as_it_was(
    embedder: Embedder, database: sqlite3.Connection, change: str
) -> None:
    _add(3)
    old = _saved_digest("p-01")

    def meanwhile() -> None:
        embedder.before_answer = None
        if change == "edited":
            _change("p-01", _page("p-01", "Sent the annual pricing."))
            return
        if change == "renamed":
            rolodex_pages.write(
                [Change("people/new-name.md", _page("new-name", "Runs security reviews."))],
                by="test",
                why="rename",
            )
        if change == "merged":
            _change("p-02", _page("p-02", "Also known as P 01. Sent the annual pricing."))
        _change("p-01", None)
        if change == "forgotten":
            rolodex_forgets.keep_out(database, [], ["people/p-01.md"], now=1.0)

    embedder.before_answer = meanwhile
    fill = _fill(database)
    await fill.look()

    assert _saved(database).get("people/p-01.md") != old
    if change != "edited":
        assert "people/p-01.md" not in _saved(database)
    await fill.look()
    assert set(_saved(database)) == {page.path for page in rolodex_pages.listed()}


@pytest.mark.anyio
async def test_a_search_embedding_a_page_never_saves_it_once_it_is_forgotten(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(2)

    def forget() -> None:
        embedder.before_answer = None
        _change("p-01", None)
        rolodex_forgets.keep_out(database, [], ["people/p-01.md"], now=1.0)

    embedder.before_answer = forget
    await _paths(database, "quote")

    assert set(_saved(database)) == {"people/p-00.md"}


def _saved_digest(slug: str) -> str:
    (doc,) = rolodex_pages.documents_at([f"people/{slug}.md"])
    return hybrid_search.page_chunks(doc)[0]


@pytest.mark.anyio
async def test_vectors_dropped_by_a_forget_of_lines_are_made_again(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(3)
    fill = _fill(database)
    await fill.look()

    search_embeddings.forget_all(database)
    await fill.look()

    assert len(_saved(database)) == 3


@pytest.mark.anyio
async def test_a_model_chosen_midway_gets_its_own_vectors_from_the_next_look(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(10)

    def choose() -> None:
        embedder.model = _model("two")

    embedder.before_answer = choose
    fill = _fill(database)
    await fill.look()

    assert len(_saved(database)) == 4
    assert fill.wait() == 0
    await fill.look()
    assert len(_saved(database, "openai:two")) == 10
    assert len(_saved(database)) == 4


@pytest.mark.anyio
async def test_a_failing_model_waits_longer_each_time_and_keeps_what_was_saved(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(20)
    fill = _fill(database)

    def then_fail() -> None:
        embedder.fails = True

    embedder.before_answer = then_fail
    waits: list[float] = []
    for _ in range(9):
        with pytest.raises(TimeoutError):
            await fill.look()
        waits.append(fill.wait())

    # Fewer pages at once, soon, until one fails alone; then longer and longer.
    assert waits[:5] == [5.0, 5.0, 10.0, 20.0, 40.0]
    assert waits[-1] == page_vectors.LONGEST_RETRY_WAIT
    assert len(_saved(database)) == 4
    assert (await _paths(database, "P 03"))[0] == "people/p-03.md"
    embedder.fails, embedder.before_answer = False, None
    await fill.look()
    assert len(_saved(database)) == 20
    assert fill.wait() == page_vectors.LOOKS_EVERY


@pytest.mark.anyio
async def test_a_model_the_user_never_chose_gets_only_the_pages_a_search_asked_for(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    embedder.chosen = False
    _add(hybrid_search.INLINE_TEXTS + 4)
    fill = _fill(database)

    await fill.look()
    assert embedder.batches == []
    await _paths(database, "quote")
    _change("p-02", _page("p-02", "Sent the annual pricing."))
    _change("p-03", None)
    await fill.look()
    await fill.look()

    sent = [text for batch in embedder.batches for text in batch]
    assert len(sent) == hybrid_search.INLINE_TEXTS + 2
    assert not any("pricing" in text or "P 03" in text for text in sent)
    assert await _paths(database, "quote") == ["people/p-02.md"]


@pytest.mark.anyio
async def test_a_page_forgotten_after_a_look_began_is_never_given_to_the_model(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(12)

    def forget_all_not_sent() -> None:
        embedder.before_answer = None
        sent = " ".join(embedder.batches[0])
        for n in range(12):
            if f"P {n:02}" not in sent:
                _change(f"p-{n:02}", None)

    embedder.before_answer = forget_all_not_sent
    await _fill(database).look()

    assert [len(batch) for batch in embedder.batches] == [4]


@pytest.mark.anyio
async def test_a_page_always_refused_is_left_out_and_the_rest_go_on(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(20)
    embedder.refuses = "Zebra"
    _change("p-07", _page("p-07", "Zebra pricing."))
    fill = _fill(database)

    waited = 0.0
    for _ in range(12):
        with suppress(ValueError):
            await fill.look()
        waited += fill.wait()

    assert set(_saved(database)) == {f"people/p-{n:02}.md" for n in range(20) if n != 7}
    alone = [batch for batch in embedder.batches if len(batch) == 1 and "Zebra" in batch[0]]
    assert len(alone) == page_vectors.MOST_REFUSALS
    assert waited < 120
    embedder.batches.clear()
    await fill.look()
    assert embedder.batches == []
    # A search finds it by its words, and the rest by meaning too.
    _change("p-01", _page("p-01", "Sent a quote."))
    await fill.look()
    assert await _paths(database, "pricing") == ["people/p-07.md", "people/p-01.md"]
    _change("p-07", _page("p-07", "Sent the annual pricing."))
    await fill.look()
    assert len(_saved(database)) == 20


@pytest.mark.anyio
async def test_a_local_model_embeds_fewer_pages_at_once_while_a_chat_runs(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    embedder.model = replace(LOCAL[0], dimensions=2)
    chat = card_work(database, card=False).id
    lease = datetime(2026, 12, 26, tzinfo=UTC).timestamp()
    database.execute("UPDATE tasks SET status='running',lease_until=? WHERE id=?", (lease, chat))
    _add(20)

    def chat_ends() -> None:
        if len(embedder.batches) == 2:
            database.execute("UPDATE tasks SET status='completed' WHERE id=?", (chat,))

    embedder.before_answer = chat_ends
    await _fill(database).look()

    assert [len(batch) for batch in embedder.batches] == [4, 4, 12]


@pytest.mark.anyio
async def test_two_engines_filling_one_rolodex_save_each_page_once(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(30)
    with closing(db.connect()) as other:
        await asyncio.gather(_fill(database).look(), _fill(other).look())
        assert _saved(other) == _saved(database)

    assert set(_saved(database)) == {page.path for page in rolodex_pages.listed()}


@pytest.mark.anyio
async def test_a_search_says_how_many_pages_it_matched_by_their_words_alone(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(20)
    context = cast("ToolContext", SimpleNamespace(database=database))

    first = json.loads(await rolodex_page_reads.search({"words": "quote"}, context))["message"]
    await _fill(database).look()
    then = json.loads(await rolodex_page_reads.search({"words": "quote"}, context))["message"]

    assert "20 pages can be found only by the words on them for now" in first
    assert "for now" not in then


@pytest.mark.anyio
async def test_a_fill_stopped_midway_goes_on_where_it_was(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(12)
    stopped = asyncio.Event()

    def stop() -> None:
        if len(embedder.batches) == 2:
            stopped.set()

    embedder.before_answer = stop
    going = asyncio.create_task(_fill(database).look())
    await stopped.wait()
    going.cancel()
    await asyncio.gather(going, return_exceptions=True)
    kept = len(_saved(database))
    assert kept == 4

    embedder.batches.clear()
    await _fill(database).look()

    assert sum(len(batch) for batch in embedder.batches) == 12 - kept
    assert len(_saved(database)) == 12


@pytest.mark.anyio
async def test_a_long_fill_ends_its_look_and_goes_on_at_once(
    embedder: Embedder, database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add(6)
    monkeypatch.setattr(page_vectors, "LOOK_LASTS", 0.0)
    fill = _fill(database)

    await fill.look()

    assert embedder.batches == []
    assert fill.wait() == 0


@pytest.mark.anyio
async def test_no_page_is_embedded_with_embeddings_off(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(3)
    embedder.model = None

    await _fill(database).look()

    assert embedder.batches == []


@pytest.mark.anyio
async def test_two_searches_at_once_during_the_fill_find_the_page_first(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(30)
    one, two, _ = await asyncio.gather(
        _paths(database, "P 03"), _paths(database, "P 03"), _fill(database).look()
    )

    assert one[0] == two[0] == "people/p-03.md"
    assert len(_saved(database)) == 30


@pytest.mark.anyio
async def test_vectors_dropped_while_a_look_reads_the_pages_are_made_again(
    embedder: Embedder, database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add(3)
    fill = _fill(database)
    await fill.look()
    read = rolodex_pages.documents

    def read_then_drop(limit: int = 500) -> list[PageDocument]:
        found = read(limit)
        with closing(db.connect()) as other:
            search_embeddings.forget_all(other)
        return found

    monkeypatch.setattr(rolodex_pages, "documents", read_then_drop)
    await fill.look()
    monkeypatch.setattr(rolodex_pages, "documents", read)
    assert _saved(database) == {}
    await fill.look()

    assert len(_saved(database)) == 3


@pytest.mark.anyio
async def test_a_model_answering_in_another_size_is_a_failure_not_tried_at_once_again(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(3)
    embedder.model = replace(_model(), dimensions=3)
    fill = _fill(database)

    for wait in (5.0, 10.0):
        with pytest.raises(ValueError, match="size"):
            await fill.look()
        assert fill.wait() == wait

    assert _saved(database) == {}


class LongChange:
    """A change to the Rolodex another thread makes, going on until `end`, which fails when the
    engine's loop stood still so long that the change gave up first."""

    def __init__(self) -> None:
        self._going, self._ended = threading.Event(), threading.Event()
        self._gave_up = False
        self._thread = threading.Thread(target=self._run)

    def _run(self) -> None:
        with one_change_at_a_time():
            self._going.set()
            self._gave_up = not self._ended.wait(timeout=HOLD_GIVES_UP)

    def begin(self) -> None:
        self._thread.start()
        assert self._going.wait(timeout=HANG_GUARD)

    def end(self) -> None:
        self._ended.set()
        self._thread.join()
        assert not self._gave_up


@pytest.fixture
def change() -> Iterator[LongChange]:
    made = LongChange()
    yield made
    made.end()


def _begin_as_pages_are_embedded(embedder: Embedder, change: LongChange) -> None:
    def begin() -> None:
        embedder.before_answer = None
        change.begin()

    embedder.before_answer = begin


@pytest.mark.anyio
async def test_the_engine_goes_on_while_a_batch_waits_for_a_change_to_the_rolodex(
    embedder: Embedder, database: sqlite3.Connection, change: LongChange
) -> None:
    _add(3)
    _begin_as_pages_are_embedded(embedder, change)

    filling = asyncio.create_task(_fill(database).look())
    assert await asyncio.to_thread(quiet_for, 0.3, filling.done)
    assert _saved(database) == {}
    await asyncio.to_thread(change.end)
    await filling

    assert len(_saved(database)) == 3


@pytest.mark.anyio
async def test_a_search_whose_pages_cant_be_saved_yet_answers_and_leaves_them_to_the_fill(
    embedder: Embedder, database: sqlite3.Connection, change: LongChange
) -> None:
    _add(3)
    _begin_as_pages_are_embedded(embedder, change)

    assert await _paths(database, "P 01") == ["people/p-01.md"]
    assert _saved(database) == {}
    change.end()
    await _fill(database).look()
    assert len(_saved(database)) == 3


@pytest.mark.anyio
@pytest.mark.parametrize("words", ["P 01", "p-01@northwind.example"])
async def test_the_engine_goes_on_while_a_search_waits_to_read_the_rolodex(
    embedder: Embedder, database: sqlite3.Connection, change: LongChange, words: str
) -> None:
    _add(3)
    change.begin()

    context = cast("ToolContext", SimpleNamespace(database=database))
    searching = asyncio.create_task(rolodex_page_reads.search({"words": words}, context))
    assert await asyncio.to_thread(quiet_for, 0.3, searching.done)
    await asyncio.to_thread(change.end)

    assert "pages" in json.loads(await searching)


@pytest.mark.anyio
async def test_vectors_that_cant_be_saved_wait_longer_each_time(
    embedder: Embedder, database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add(3)
    fill = _fill(database)

    def full_disk(*_: object) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(search_embeddings, "save_rolodex_vectors", full_disk)
    waits: list[float] = []
    for _ in range(3):
        with pytest.raises(sqlite3.OperationalError):
            await fill.look()
        waits.append(fill.wait())

    assert waits == [5.0, 10.0, 20.0]


@pytest.mark.anyio
async def test_a_search_on_another_connection_finds_what_the_fill_made(
    embedder: Embedder, database: sqlite3.Connection
) -> None:
    _add(20)
    _change("p-07", _page("p-07", "Sent the annual pricing."))
    with closing(db.connect()) as early:
        assert await _paths(early, "quote") == []

    await _fill(database).look()

    with closing(db.connect()) as late:
        assert await _paths(late, "quote") == ["people/p-07.md"]
