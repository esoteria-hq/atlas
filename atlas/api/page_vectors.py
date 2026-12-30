"""The engine's fill of Rolodex page vectors: after a start, an import or an edit, every page a
meaning-based search reads is embedded behind the user's work, so no search waits for it
(`hybrid_search`)."""

import asyncio
import sqlite3
import time
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from typing import Any

import numpy as np

from atlas import config_embeddings, host_load
from atlas.api.engine_work import Concern, Every
from atlas.connections.reach import Using
from atlas.embedding_models import EmbeddingModel, LocalEmbeddingModel
from atlas.harness.agent import Clock
from atlas.store import rolodex_pages, search_embeddings, task_counts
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
# While a chat or Compose runs, a local model embeds this many at once and then rests this share of
# the time they took, which leaves it about a quarter of the processor time it would use.
_BESIDE_USER_BATCH = 4
_BESIDE_USER_REST = 3.0
# Seconds between looks for the end of a change to the Rolodex, before a batch is saved.
CHANGE_LOOKS_EVERY = 0.1
# How often a page is refused on its own before it is left out until it changes.
MOST_REFUSALS = 3
# How long the fill rests after each batch otherwise, as a share of the time that batch took.
_RESTS: Mapping[host_load.Pressure, float] = {"normal": 0.2, "elevated": 1.0, "high": 2.0}

type _Page = tuple[str, str, list[str]]


class PageVectors:
    """One profile's fill, run by one supervised loop, so one batch goes at a time."""

    def __init__(self, database: sqlite3.Connection, clock: Clock) -> None:
        self._database = database
        self._clock = clock
        # The Rolodex's newest change, the model, its count of vectors and the pages searches left,
        # as a look read them, finding nothing to embed.
        self._full: tuple[str | None, str, int, frozenset[str] | None] | None = None
        self._more = False
        self._failures = 0
        # The most texts at once after a batch failed: halved until the page refused is found.
        self._most: int | None = None
        # How often each page was refused on its own, by model id and digest.
        self._refused: Counter[tuple[str, str]] = Counter()

    def wait(self) -> float:
        """Seconds until the next look."""
        if self._failures:
            return min(LOOKS_EVERY * 2 ** (self._failures - 1), LONGEST_RETRY_WAIT)
        return 0.0 if self._more else LOOKS_EVERY

    async def look(self) -> None:
        """Embed the pages with no vector, newest first, for up to `LOOK_LASTS` seconds. A model
        the user never chose is given only the pages a search asked it for, as they were then."""
        self._more = False
        model = config_embeddings.active_embedding_model()
        if model is None or host_load.power_paused():
            return
        asked = _asked(model)
        head = await asyncio.to_thread(rolodex_pages.head)
        if self._full == (head, model.id, self._count(model), asked):
            return
        embedded_at = search_embeddings.rolodex_hashes(self._database, model.id)
        waiting = [
            page
            for page in await asyncio.to_thread(_waiting, embedded_at)
            if (asked is None or page[1] in asked)
            and self._refused[model.id, page[1]] < MOST_REFUSALS
        ]
        if not waiting:
            self._full = (head, model.id, len(embedded_at), asked)
            return
        waiting.sort(key=lambda page: self._refused[model.id, page[1]])
        # real clock: how long this look has embedded
        ends = time.monotonic() + LOOK_LASTS
        while waiting:
            # real clock: how long this look has embedded
            if time.monotonic() >= ends or not _still_wanted(model, asked):
                self._more = True
                return
            beside_user = isinstance(model, LocalEmbeddingModel) and self._user_waits()
            batch = _next_batch(waiting, self._batch_size(model, beside_user=beside_user))
            del waiting[: len(batch)]
            await self._embed(model, batch, beside_user=beside_user)

    async def _embed(
        self, model: EmbeddingModel, batch: Sequence[_Page], *, beside_user: bool
    ) -> None:
        # A page changed or forgotten since the look read it is never given to the model.
        batch = await asyncio.to_thread(_unchanged, batch)
        if not batch:
            return
        began = time.monotonic()  # real clock: how long the batch took, which its rest follows
        texts = [piece for _, _, pieces in batch for piece in pieces]
        try:
            embedded = await hybrid_search.embed_batched(model, texts)
            if embedded.shape != (len(texts), model.dimensions):
                raise ValueError(f"{model.id} answered with vectors of another size")
        except Exception:
            self._note_failure(model, batch, len(texts))
            raise
        try:
            await self._save(model, batch, embedded)
        except Exception:
            self._failures += 1
            raise
        self._failures = 0
        if self._most is not None:
            self._most = self._most * 2 if self._most < CLOUD_BATCH else None
        took = time.monotonic() - began  # real clock: how long the batch took
        rest = _RESTS[host_load.current_pressure()]
        if beside_user:
            rest = max(rest, _BESIDE_USER_REST)
        await asyncio.sleep(took * rest)  # noqa: TID251 - a rest between batches, so the user's work goes first

    def _note_failure(self, model: EmbeddingModel, batch: Sequence[_Page], texts: int) -> None:
        """The next look tries fewer pages at once, soon, until one fails on its own: that one goes
        last from then on, and waits grow."""
        if len(batch) > 1:
            self._most = max(1, texts // 2)
            self._failures = max(1, self._failures)
            return
        self._refused[model.id, batch[0][1]] += 1
        self._failures += 1

    async def _save(
        self, model: EmbeddingModel, batch: Sequence[_Page], embedded: np.ndarray[Any, Any]
    ) -> None:
        """Save the batch between changes to the Rolodex: a long one never holds up the engine."""
        saved = False
        while not saved:
            try:
                hybrid_search.save_page_vectors(self._database, model, batch, embedded)
                saved = True
            except ChangeGoing:
                await asyncio.sleep(CHANGE_LOOKS_EVERY)  # noqa: TID251 - a look for the end of a change, which says nothing as it ends

    def _count(self, model: EmbeddingModel) -> int:
        return search_embeddings.rolodex_count(self._database, model.id)

    def _user_waits(self) -> bool:
        now = self._clock().timestamp()
        return task_counts.running(self._database, now=now) > task_counts.running(
            self._database, now=now, background=True
        )

    def _batch_size(self, model: EmbeddingModel, *, beside_user: bool) -> int:
        size = LOCAL_BATCH if isinstance(model, LocalEmbeddingModel) else CLOUD_BATCH
        if beside_user:
            size = _BESIDE_USER_BATCH
        return size if self._most is None else min(size, self._most)


def concerns(using: Using, work: Collection[str]) -> list[Concern]:
    """The engine's concern keeping every page's vector, when `work` asks for `page_vectors`."""
    if "page_vectors" not in work:
        return []
    vectors = PageVectors(using.database, using.clock)
    failed = "embedding the Rolodex's pages for search failed; a later look tries again"
    return [Concern("page_vectors", cadence=Every(vectors.wait, vectors.look, failed=failed))]


def _waiting(embedded_at: Mapping[str, str]) -> list[_Page]:
    found: list[_Page] = []
    for doc in rolodex_pages.documents(limit=hybrid_search.MAX_CANDIDATES):
        digest, pieces = hybrid_search.page_chunks(doc)
        if embedded_at.get(doc.page.path) != digest:
            found.append((doc.page.path, digest, pieces))
    return found


def _asked(model: EmbeddingModel) -> frozenset[str] | None:
    """The only pages `model` may be given, by digest: those a search left; None is every page."""
    return None if config_embeddings.may_embed_ahead(model) else hybrid_search.left_to_fill(model)


def _still_wanted(model: EmbeddingModel, asked: frozenset[str] | None) -> bool:
    return config_embeddings.active_embedding_model() == model and _asked(model) == asked


def _unchanged(batch: Sequence[_Page]) -> list[_Page]:
    docs = rolodex_pages.documents_at([path for path, _, _ in batch])
    now = {doc.page.path: hybrid_search.page_chunks(doc)[0] for doc in docs}
    return [page for page in batch if now.get(page[0]) == page[1]]


def _next_batch(waiting: Sequence[_Page], size: int) -> list[_Page]:
    batch: list[_Page] = []
    texts = 0
    for page in waiting:
        texts += len(page[2])
        if batch and texts > size:
            break
        batch.append(page)
    return batch
