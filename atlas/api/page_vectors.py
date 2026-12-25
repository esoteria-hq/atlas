"""The engine's fill of Rolodex page vectors: after a start, an import or an edit, every page a
meaning-based search reads is embedded behind the user's work, so no search waits for it
(`hybrid_search`)."""

import asyncio
import sqlite3
import time
from collections.abc import Collection, Iterator, Mapping, Sequence
from typing import Any

import numpy as np

from atlas import config_embeddings, host_load
from atlas.api.engine_work import Concern, Every
from atlas.embedding_models import EmbeddingModel, LocalEmbeddingModel
from atlas.store import rolodex_pages, search_embeddings
from atlas.store.rolodex_lock import ChangeGoing
from atlas.tools import hybrid_search

# Seconds between looks for pages to embed, while there are none.
LOOKS_EVERY = 5.0
# Seconds a look embeds for before the next reads the pages again, the newest edits first.
LOOK_LASTS = 30.0
# The longest wait after embedding failed again and again, in seconds; the first is `LOOKS_EVERY`.
LONGEST_RETRY_WAIT = 300.0
# Texts embedded, then saved, at once: what a restart loses.
LOCAL_BATCH = 16
CLOUD_BATCH = 128
# Seconds between looks for the end of a change to the Rolodex, before a batch is saved.
CHANGE_LOOKS_EVERY = 0.1
# How long the fill rests after each batch, as a share of the time that batch took, so the
# computer's cores are free in between.
_RESTS: Mapping[host_load.Pressure, float] = {"normal": 0.5, "elevated": 1.0, "high": 2.0}

type _Page = tuple[str, str, list[str]]


class PageVectors:
    """One profile's fill, run by one supervised loop, so one batch goes at a time."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        # The Rolodex's newest change, the model and its count of vectors as a look read them,
        # finding every page with its vector.
        self._full: tuple[str | None, str, int] | None = None
        self._more = False
        self._failures = 0

    def wait(self) -> float:
        """Seconds until the next look."""
        if self._failures:
            return min(LOOKS_EVERY * 2 ** (self._failures - 1), LONGEST_RETRY_WAIT)
        return 0.0 if self._more else LOOKS_EVERY

    async def look(self) -> None:
        """Embed the pages with no vector, newest first, for up to `LOOK_LASTS` seconds."""
        self._more = False
        model = config_embeddings.active_embedding_model()
        if model is None or host_load.power_paused():
            return
        head = await asyncio.to_thread(rolodex_pages.head)
        if self._full == (head, model.id, self._count(model)):
            return
        embedded_at = search_embeddings.rolodex_hashes(self._database, model.id)
        waiting = await asyncio.to_thread(_waiting, embedded_at)
        if not waiting:
            self._full = (head, model.id, len(embedded_at))
            return
        # real clock: how long this look has embedded
        ends = time.monotonic() + LOOK_LASTS
        for batch in _batches(waiting, _batch_size(model)):
            # real clock: how long this look has embedded
            if time.monotonic() >= ends or config_embeddings.active_embedding_model() != model:
                self._more = True
                return
            await self._embed(model, batch)

    async def _embed(self, model: EmbeddingModel, batch: Sequence[_Page]) -> None:
        began = time.monotonic()  # real clock: how long the batch took, which its rest follows
        texts = [piece for _, _, pieces in batch for piece in pieces]
        try:
            embedded = await hybrid_search.embed_batched(model, texts)
            if embedded.shape != (len(texts), model.dimensions):
                raise ValueError(f"{model.id} answered with vectors of another size")
            await self._save(model, batch, embedded)
        except Exception:
            self._failures += 1
            raise
        self._failures = 0
        took = time.monotonic() - began  # real clock: how long the batch took
        await asyncio.sleep(took * _RESTS[host_load.current_pressure()])  # noqa: TID251 - a rest between batches, so the user's work goes first

    async def _save(
        self, model: EmbeddingModel, batch: Sequence[_Page], embedded: np.ndarray[Any, Any]
    ) -> None:
        """Save the batch between changes to the Rolodex: a long one never holds up the engine."""
        saved = False
        while not saved:
            try:
                hybrid_search.save_page_vectors(self._database, model, batch, embedded, wait=False)
                saved = True
            except ChangeGoing:
                await asyncio.sleep(CHANGE_LOOKS_EVERY)  # noqa: TID251 - a look for the end of a change, which says nothing as it ends

    def _count(self, model: EmbeddingModel) -> int:
        return search_embeddings.rolodex_count(self._database, model.id)


def concerns(database: sqlite3.Connection, work: Collection[str]) -> list[Concern]:
    """The engine's concern keeping every page's vector, when `work` asks for `page_vectors`."""
    if "page_vectors" not in work:
        return []
    vectors = PageVectors(database)
    failed = "embedding the Rolodex's pages for search failed; a later look tries again"
    return [Concern("page_vectors", cadence=Every(vectors.wait, vectors.look, failed=failed))]


def _waiting(embedded_at: Mapping[str, str]) -> list[_Page]:
    found: list[_Page] = []
    for doc in rolodex_pages.documents(limit=hybrid_search.MAX_CANDIDATES):
        digest, pieces = hybrid_search.page_chunks(doc)
        if embedded_at.get(doc.page.path) != digest:
            found.append((doc.page.path, digest, pieces))
    return found


def _batch_size(model: EmbeddingModel) -> int:
    return LOCAL_BATCH if isinstance(model, LocalEmbeddingModel) else CLOUD_BATCH


def _batches(waiting: Sequence[_Page], size: int) -> Iterator[list[_Page]]:
    batch: list[_Page] = []
    texts = 0
    for page in waiting:
        if batch and texts + len(page[2]) > size:
            yield batch
            batch, texts = [], 0
        batch.append(page)
        texts += len(page[2])
    if batch:
        yield batch
