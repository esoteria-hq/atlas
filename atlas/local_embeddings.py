"""Local ONNX embedding models on this computer: on-demand SHA-256-verified downloads into
`models/embeddings/<model_id>/`, pure-Python WordPiece tokenization, and lazy ONNX Runtime CPU
inference."""

import asyncio
import hashlib
import importlib
import logging
import os
import shutil
import tempfile
import threading
import unicodedata
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, nullcontext, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

import httpx
import numpy as np

from atlas import paths
from atlas.embedding_models import LocalEmbeddingModel, PinnedFile
from atlas.file_locks import LockFile

logger = logging.getLogger(__name__)

type EmbeddingDownloadState = Literal["installed", "downloading", "missing", "failed"]
type Progress = Callable[[int, int], None]


class _LocalEmbeddingUnavailable(RuntimeError):
    """Atlas couldn't prepare or run a local embedding model."""


class BadCopy(_LocalEmbeddingUnavailable):
    """A download arrived, but not the pinned size or SHA-256 checksum."""


@dataclass(frozen=True)
class InstalledEmbedding:
    folder: Path
    weights: Path
    vocab: Path


def _folder(model: LocalEmbeddingModel) -> Path:
    return paths.atlas_home() / "models" / "embeddings" / model.id


def _present(pinned: PinnedFile, target: Path) -> bool:
    try:
        return target.is_file() and target.stat().st_size == pinned.size
    except OSError:
        return False


def on_disk(model: LocalEmbeddingModel) -> InstalledEmbedding | None:
    """The model's weights and vocab paths when both files are complete on disk; else None."""
    folder = _folder(model)
    weights = folder / model.weights.name
    vocab = folder / model.vocab.name
    if _present(model.weights, weights) and _present(model.vocab, vocab):
        return InstalledEmbedding(folder=folder, weights=weights, vocab=vocab)
    return None


class _Received:
    def __init__(self, total: int, progress: Progress | None) -> None:
        self.received = 0
        self.total = total
        self._progress = progress

    def add(self, count: int) -> None:
        self.received += count
        if self._progress is not None:
            self._progress(self.received, self.total)


@asynccontextmanager
async def _install_lock(folder: Path) -> AsyncGenerator[None, None]:
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    lock = LockFile(folder / ".install.lock")
    await asyncio.to_thread(lock.take)
    try:
        yield
    finally:
        lock.close()


async def _download(
    client: httpx.AsyncClient, pinned: PinnedFile, target: Path, received: _Received
) -> None:
    await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".part")
    tmp = Path(tmp_name)
    hasher = hashlib.sha256()
    got = 0
    try:
        with os.fdopen(fd, "wb") as handle:
            async with client.stream("GET", pinned.url, follow_redirects=True) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes(65536):
                    handle.write(chunk)
                    hasher.update(chunk)
                    got += len(chunk)
                    received.add(len(chunk))
        if got != pinned.size or hasher.hexdigest() != pinned.sha256:
            raise BadCopy(f"{pinned.name} arrived damaged (size or checksum mismatch).")
        os.replace(tmp, target)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise


async def install(
    model: LocalEmbeddingModel,
    *,
    http: httpx.AsyncClient | None = None,
    progress: Progress | None = None,
) -> InstalledEmbedding:
    """Download and verify `model`'s pinned ONNX weights and vocab into `models/embeddings/`."""
    folder = _folder(model)
    weights = folder / model.weights.name
    vocab = folder / model.vocab.name
    try:
        async with _install_lock(folder):
            missing = [
                (pinned, target)
                for pinned, target in ((model.weights, weights), (model.vocab, vocab))
                if not _present(pinned, target)
            ]
            if missing:
                total = sum(pinned.size for pinned, _ in missing)
                received = _Received(total, progress)
                client = (
                    nullcontext(http)
                    if http is not None
                    else httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=15.0))
                )
                async with client as fetcher:
                    for pinned, target in missing:
                        await _download(fetcher, pinned, target, received)
    except BadCopy:
        raise
    except (OSError, httpx.HTTPError):
        raise _LocalEmbeddingUnavailable(
            f"Atlas couldn't download {model.name}. Check your connection and disk space."
        ) from None
    return InstalledEmbedding(folder=folder, weights=weights, vocab=vocab)


class LocalEmbeddingDownloads:
    """Live download state for local embedding models in this engine."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._progress: dict[str, tuple[int, int]] = {}
        self._failed: set[str] = set()

    def state(self, model: LocalEmbeddingModel) -> EmbeddingDownloadState:
        if on_disk(model) is not None:
            return "installed"
        task = self._tasks.get(model.id)
        if task is not None and not task.done():
            return "downloading"
        return "failed" if model.id in self._failed else "missing"

    def progress(self, model: LocalEmbeddingModel) -> tuple[int, int] | None:
        task = self._tasks.get(model.id)
        if task is not None and not task.done():
            return self._progress.get(model.id)
        return None

    def start(self, model: LocalEmbeddingModel, *, http: httpx.AsyncClient | None = None) -> None:
        if on_disk(model) is not None:
            return
        running = self._tasks.get(model.id)
        if running is not None and not running.done():
            return
        self._failed.discard(model.id)
        self._progress[model.id] = (0, model.total_bytes)

        async def _run() -> None:
            try:
                await install(
                    model,
                    http=http,
                    progress=lambda rec, tot: self._progress.__setitem__(model.id, (rec, tot)),
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - background download marks failed state
                logger.warning("Local embedding download %s failed: %s", model.id, error)
                self._failed.add(model.id)
            finally:
                self._progress.pop(model.id, None)

        self._tasks[model.id] = asyncio.create_task(_run(), name=f"embedding-download-{model.id}")

    async def cancel(self, model: LocalEmbeddingModel) -> None:
        task = self._tasks.pop(model.id, None)
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self._progress.pop(model.id, None)
        self._failed.discard(model.id)

    async def delete(self, model: LocalEmbeddingModel) -> None:
        await self.cancel(model)
        _release_session(model.id)
        folder = _folder(model)
        if folder.exists():
            await asyncio.to_thread(shutil.rmtree, folder, True)

    async def stop(self) -> None:
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task


class WordPieceTokenizer:
    """Minimal pure-Python BERT WordPiece tokenizer reading standard `vocab.txt`."""

    def __init__(self, vocab_path: Path, max_len: int = 256) -> None:
        lines = vocab_path.read_text(encoding="utf-8").splitlines()
        self.vocab = {tok: i for i, tok in enumerate(lines)}
        self.cls_id = self.vocab["[CLS]"]
        self.sep_id = self.vocab["[SEP]"]
        self.unk_id = self.vocab["[UNK]"]
        self.pad_id = self.vocab["[PAD]"]
        self.max_len = max_len

    def _basic_tokens(self, text: str) -> list[str]:
        normalized = unicodedata.normalize("NFD", text.lower())
        out: list[str] = []
        buf: list[str] = []
        for ch in normalized:
            cat = unicodedata.category(ch)
            if cat == "Mn":
                continue
            code = ord(ch)
            if ch.isspace() or cat.startswith("C"):
                if buf:
                    out.append("".join(buf))
                    buf = []
            elif cat.startswith("P") or _is_ascii_punct(code):
                if buf:
                    out.append("".join(buf))
                    buf = []
                out.append(ch)
            else:
                buf.append(ch)
        if buf:
            out.append("".join(buf))
        return out

    def _wordpiece(self, token: str) -> list[int]:
        if token in self.vocab:
            return [self.vocab[token]]
        if len(token) > 100:
            return [self.unk_id]
        ids: list[int] = []
        start = 0
        while start < len(token):
            end = len(token)
            found: int | None = None
            while start < end:
                sub = token[start:end] if start == 0 else f"##{token[start:end]}"
                if sub in self.vocab:
                    found = self.vocab[sub]
                    break
                end -= 1
            if found is None:
                return [self.unk_id]
            ids.append(found)
            start = end
        return ids

    def encode_batch(
        self, texts: list[str]
    ) -> tuple[np.ndarray[Any, Any], np.ndarray[Any, Any], np.ndarray[Any, Any]]:
        seqs: list[list[int]] = []
        for text in texts:
            ids = [self.cls_id]
            for tok in self._basic_tokens(text):
                ids.extend(self._wordpiece(tok))
                if len(ids) >= self.max_len - 1:
                    break
            seqs.append([*ids[: self.max_len - 1], self.sep_id])
        width = max(len(seq) for seq in seqs)
        input_ids = np.full((len(seqs), width), self.pad_id, dtype=np.int64)
        mask = np.zeros((len(seqs), width), dtype=np.int64)
        type_ids = np.zeros((len(seqs), width), dtype=np.int64)
        for row, seq in enumerate(seqs):
            input_ids[row, : len(seq)] = seq
            mask[row, : len(seq)] = 1
        return input_ids, mask, type_ids


def _is_ascii_punct(code: int) -> bool:
    return (33 <= code <= 47) or (58 <= code <= 64) or (91 <= code <= 96) or (123 <= code <= 126)


_SESSION_LOCK = threading.Lock()
_SESSIONS: dict[str, tuple[Path, Any, WordPieceTokenizer]] = {}


def _release_session(model_id: str) -> None:
    """Release any cached ONNX Runtime session for `model_id`."""
    with _SESSION_LOCK:
        _SESSIONS.pop(model_id, None)


def _session(model: LocalEmbeddingModel) -> tuple[Any, WordPieceTokenizer]:
    installed = on_disk(model)
    if installed is None:
        raise _LocalEmbeddingUnavailable(f"{model.name} is not downloaded.")
    with _SESSION_LOCK:
        cached = _SESSIONS.get(model.id)
        if cached is not None and cached[0] == installed.weights:
            return cached[1], cached[2]
        ort: Any = importlib.import_module("onnxruntime")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = min(4, os.cpu_count() or 2)
        opts.inter_op_num_threads = 1
        session = ort.InferenceSession(
            str(installed.weights), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        tokenizer = WordPieceTokenizer(installed.vocab)
        _SESSIONS[model.id] = (installed.weights, session, tokenizer)
        return session, tokenizer


def embed_local(
    model: LocalEmbeddingModel,
    texts: list[str],
    *,
    is_query: bool = False,
    batch_size: int = 16,
) -> np.ndarray[Any, Any]:
    """Embed `texts` into L2-normalized float32 vectors using `model` on CPU."""
    if not texts:
        return np.zeros((0, model.dimensions), dtype=np.float32)
    session, tokenizer = _session(model)
    input_names = {entry.name for entry in session.get_inputs()}
    prepared = [f"{model.query_prefix}{text}" for text in texts] if is_query else texts
    chunks: list[np.ndarray[Any, Any]] = []
    for offset in range(0, len(prepared), batch_size):
        batch = prepared[offset : offset + batch_size]
        ids, mask, type_ids = tokenizer.encode_batch(batch)
        feeds: dict[str, Any] = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in input_names:
            feeds["token_type_ids"] = type_ids
        hidden = cast(np.ndarray[Any, Any], session.run(None, feeds)[0])
        if model.pooling == "cls":
            vec = hidden[:, 0, :]
        else:
            weights = mask[:, :, None].astype(np.float32)
            vec = (hidden * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
        norms = np.linalg.norm(vec, axis=1, keepdims=True)
        chunks.append((vec / np.clip(norms, 1e-12, None)).astype(np.float32))
    return np.vstack(chunks)
