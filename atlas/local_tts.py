"""Local Kokoro-82M ONNX text-to-speech on this computer: pinned SHA-256 downloads into
`models/tts/<model_id>/`, lazy ONNX Runtime CPU synthesis, and PyAV MP3 encoding."""

import asyncio
import hashlib
import importlib
import io
import json
import logging
import os
import shutil
import tempfile
import threading
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from contextlib import asynccontextmanager, nullcontext, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

import httpx
import numpy as np

from atlas import paths, tts_models
from atlas.file_locks import LockFile
from atlas.kokoro_phonemizer import (
    KOKORO_VOCAB as KOKORO_VOCAB,
)
from atlas.kokoro_phonemizer import (
    MAX_PHONEME_TOKENS as MAX_PHONEME_TOKENS,
)
from atlas.kokoro_phonemizer import (
    KokoroPhonemizer as KokoroPhonemizer,
)
from atlas.tts_models import LocalTtsModel, PinnedTtsFile, TtsAccent

logger = logging.getLogger(__name__)

type TtsDownloadState = Literal["installed", "downloading", "missing", "failed"]
type Progress = Callable[[int, int], None]

SAMPLE_RATE = 24_000
MIN_SPEED = 0.5
MAX_SPEED = 2.0
_PAUSE_SAMPLES = int(SAMPLE_RATE * 0.12)
_PCM_PAUSE_BYTES = np.zeros(_PAUSE_SAMPLES, dtype=np.int16).tobytes()


class LocalTtsUnavailable(RuntimeError):
    """Atlas couldn't prepare or run its local voice model; the message is user-facing."""


class BadCopy(LocalTtsUnavailable):
    """A downloaded local TTS file failed its pinned size or SHA-256 check."""


@dataclass(frozen=True)
class InstalledTts:
    """Verified local TTS model files on disk."""

    model_id: str
    folder: Path
    weights: Path
    voices_file: Path
    replaced: Path | None = None
    """The earlier weights file, which goes once `weights` has loaded."""


def _folder(model: LocalTtsModel) -> Path:
    return paths.atlas_home() / "models" / "tts" / model.id


def _present(pinned: PinnedTtsFile, target: Path) -> bool:
    try:
        return target.is_file() and target.stat().st_size == pinned.size
    except OSError:
        return False


def _up_to_date(model: LocalTtsModel) -> bool:
    folder = _folder(model)
    return all(_present(pinned, folder / pinned.name) for pinned in model.files)


def _installed(model: LocalTtsModel, weights: PinnedTtsFile) -> InstalledTts:
    folder, earlier = _folder(model), model.earlier_weights
    return InstalledTts(
        model_id=model.id,
        folder=folder,
        weights=folder / weights.name,
        voices_file=folder / model.voices_file.name,
        replaced=folder / earlier.name if earlier and weights is not earlier else None,
    )


def on_disk(model: LocalTtsModel) -> InstalledTts | None:
    """The installed TTS files when every pinned asset is complete on disk, the earlier weights
    standing in until the pinned ones arrive; else None."""
    if _up_to_date(model):
        return _installed(model, model.weights)
    folder, earlier = _folder(model), model.earlier_weights
    if earlier and all(
        _present(pinned, folder / pinned.name)
        for pinned in (earlier, model.voices_file, *model.lexicons)
    ):
        return _installed(model, earlier)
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
async def _install_lock(folder: Path) -> AsyncGenerator[None]:
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    lock = LockFile(folder / ".install.lock")
    await asyncio.to_thread(lock.take)
    try:
        yield
    finally:
        lock.close()


async def _download(
    client: httpx.AsyncClient, pinned: PinnedTtsFile, target: Path, received: _Received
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
                    if got > pinned.size:
                        break
        if got != pinned.size or hasher.hexdigest() != pinned.sha256:
            raise BadCopy(f"{pinned.name} arrived damaged (size or checksum mismatch).")
        os.replace(tmp, target)
    except BaseException:
        with suppress(OSError):
            os.unlink(tmp)
        raise


def _network() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=15.0))


async def install(
    model: LocalTtsModel,
    *,
    http: httpx.AsyncClient | None = None,
    progress: Progress | None = None,
) -> InstalledTts:
    """Download and verify `model`'s pinned ONNX weights, voices, and lexicons."""
    folder = _folder(model)
    try:
        async with _install_lock(folder):
            missing = [
                (pinned, folder / pinned.name)
                for pinned in model.files
                if not _present(pinned, folder / pinned.name)
            ]
            if missing:
                total = sum(pinned.size for pinned, _ in missing)
                received = _Received(total, progress)
                client = nullcontext(http) if http is not None else _network()
                async with client as fetcher:
                    for pinned, target in missing:
                        await _download(fetcher, pinned, target, received)
    except BadCopy:
        raise
    except (OSError, httpx.HTTPError):
        raise LocalTtsUnavailable(
            f"Atlas couldn't download {model.name}. Check your connection and disk space."
        ) from None
    return _installed(model, model.weights)


class LocalTtsDownloads:
    """Live download state for built-in local TTS models in this engine."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[LocalTtsUnavailable | None]] = {}
        self._progress: dict[str, tuple[int, int]] = {}
        self._failed: set[str] = set()
        self._stopped: set[str] = set()
        self._began_on_earlier: dict[str, bool] = {}

    def began_on_earlier_weights(self, model: LocalTtsModel) -> bool:
        """Whether `model`'s earlier weights were its voice when this engine was first asked. The
        answer holds until the engine restarts, so a reply is cut one way while it plays."""
        if model.id not in self._began_on_earlier:
            self._began_on_earlier[model.id] = on_disk(model) is not None and not _up_to_date(model)
        return self._began_on_earlier[model.id]

    def state(self, model: LocalTtsModel) -> TtsDownloadState:
        if _up_to_date(model):
            return "installed"
        task = self._tasks.get(model.id)
        if task is not None and not task.done():
            return "downloading"
        if on_disk(model) is not None:
            return "installed"
        return "failed" if model.id in self._failed else "missing"

    def progress(self, model: LocalTtsModel) -> tuple[int, int] | None:
        task = self._tasks.get(model.id)
        if task is not None and not task.done():
            return self._progress.get(model.id)
        return None

    def prefetch(self, model: LocalTtsModel) -> None:
        """Start downloading `model` silently unless already up to date, running, failed, or
        explicitly cancelled by the user."""
        if model.id in self._stopped or model.id in self._failed:
            return
        self.start(model)

    def start(self, model: LocalTtsModel, *, http: httpx.AsyncClient | None = None) -> None:
        self._stopped.discard(model.id)
        if _up_to_date(model):
            return
        running = self._tasks.get(model.id)
        if running is not None and not running.done():
            return
        self._failed.discard(model.id)
        self._progress[model.id] = (0, model.total_bytes)

        async def _run() -> LocalTtsUnavailable | None:
            try:
                await install(
                    model,
                    http=http,
                    progress=lambda rec, tot: self._progress.__setitem__(model.id, (rec, tot)),
                )
            except asyncio.CancelledError:
                raise
            except LocalTtsUnavailable as error:
                logger.warning("Local TTS download %s failed: %s", model.id, error)
                self._failed.add(model.id)
                return error
            except Exception as error:  # noqa: BLE001 - background download marks failed state
                logger.warning("Local TTS download %s failed: %s", model.id, error)
                self._failed.add(model.id)
                return LocalTtsUnavailable(
                    f"Atlas couldn't download {model.name}. Try again in Settings."
                )
            else:
                return None
            finally:
                self._progress.pop(model.id, None)

        self._tasks[model.id] = asyncio.create_task(_run(), name=f"tts-download-{model.id}")

    async def downloaded(self, model: LocalTtsModel) -> LocalTtsUnavailable | None:
        """Wait for an in-flight download of `model` to finish; returns its error or None."""
        task = self._tasks.get(model.id)
        if task is None:
            return None
        await asyncio.wait([task])
        return None if task.cancelled() else task.result()

    async def cancel(self, model: LocalTtsModel) -> None:
        self._stopped.add(model.id)
        task = self._tasks.pop(model.id, None)
        if task is not None and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self._progress.pop(model.id, None)
        self._failed.discard(model.id)

    async def delete(self, model: LocalTtsModel) -> None:
        await self.cancel(model)
        _release_cache(model.id)
        folder = _folder(model)
        if folder.exists():
            await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)

    async def stop(self) -> None:
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task


_CACHE_LOCK = threading.Lock()
_SESSIONS: dict[str, tuple[Path, Any]] = {}
_VOICES: dict[str, dict[str, np.ndarray[Any, Any]]] = {}
_PHONEMIZERS: dict[tuple[str, TtsAccent], KokoroPhonemizer] = {}


def _release_cache(model_id: str) -> None:
    with _CACHE_LOCK:
        _SESSIONS.pop(model_id, None)
        _VOICES.pop(model_id, None)
        for key in [k for k in _PHONEMIZERS if k[0] == model_id]:
            _PHONEMIZERS.pop(key, None)


def _load_session(weights_path: Path) -> Any:
    ort: Any = importlib.import_module("onnxruntime")
    options = ort.SessionOptions()
    options.intra_op_num_threads = max(1, min(4, os.cpu_count() or 2))
    return ort.InferenceSession(
        str(weights_path),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )


def _get_session(installed: InstalledTts) -> Any:
    with _CACHE_LOCK:
        weights, session = _SESSIONS.get(installed.model_id, (None, None))
        if session is None or weights == installed.replaced:
            session = _load_session(installed.weights)
            _SESSIONS[installed.model_id] = (installed.weights, session)
            if installed.replaced is not None:
                with suppress(OSError):
                    installed.replaced.unlink(missing_ok=True)
        return session


def _get_voice_pack(installed: InstalledTts, voice_id: str) -> np.ndarray[Any, Any]:
    with _CACHE_LOCK:
        pack = _VOICES.get(installed.model_id)
        if pack is None:
            loaded = np.load(installed.voices_file)
            pack = {name: np.asarray(loaded[name], dtype=np.float32) for name in loaded.files}
            loaded.close()
            _VOICES[installed.model_id] = pack
    if voice_id in pack:
        return pack[voice_id]
    return pack[tts_models.DEFAULT_LOCAL_VOICE]


def _get_phonemizer(installed: InstalledTts, accent: TtsAccent) -> KokoroPhonemizer:
    key = (installed.model_id, accent)
    with _CACHE_LOCK:
        cached = _PHONEMIZERS.get(key)
        if cached is not None:
            return cached
    prefix = "gb" if accent == "gb" else "us"
    gold = json.loads((installed.folder / f"{prefix}_gold.json").read_text(encoding="utf-8"))
    silver = json.loads((installed.folder / f"{prefix}_silver.json").read_text(encoding="utf-8"))
    phonemizer = KokoroPhonemizer(gold, silver)
    with _CACHE_LOCK:
        _PHONEMIZERS[key] = phonemizer
    return phonemizer


def encode_mp3(samples: np.ndarray[Any, Any], *, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Encode mono float32 PCM (`[-1, 1]`) into MP3 bytes using Atlas's bundled PyAV."""
    import av

    pcm = np.clip(samples.reshape(-1), -1.0, 1.0)
    pcm16 = (pcm * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    raw_container = cast(Any, av.open(buf, mode="w", format="mp3"))
    with raw_container as container:
        stream = container.add_stream("libmp3lame", rate=sample_rate)
        stream.layout = "mono"
        frame = av.AudioFrame.from_ndarray(pcm16[None, :], format="s16", layout="mono")
        frame.sample_rate = sample_rate
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return buf.getvalue()


def _clamp_speed(speed: float) -> float:
    """Clamp speech playback speed to Kokoro's supported `[0.5, 2.0]` range."""
    return max(MIN_SPEED, min(MAX_SPEED, float(speed)))


def _float32_to_pcm16(samples: np.ndarray[Any, Any]) -> bytes:
    pcm = np.clip(samples.reshape(-1), -1.0, 1.0)
    return (pcm * 32767.0).astype("<i2").tobytes()


def _prepare_chunks(text: str, voice_id: str, installed: InstalledTts) -> list[list[int]]:
    voice_meta = tts_models.local_voice(voice_id)
    accent: TtsAccent = voice_meta.accent if voice_meta and voice_meta.accent else "us"
    phonemizer = _get_phonemizer(installed, accent)
    chunks = phonemizer.tokenize_chunks(phonemizer.phonemize(text))
    if not chunks:
        raise LocalTtsUnavailable("There were no speakable words in that voice memo.")
    return chunks


def _run_chunk(
    session: Any,
    voice_pack: np.ndarray[Any, Any],
    chunk: list[int],
    speed_array: np.ndarray[Any, Any],
) -> np.ndarray[Any, Any]:
    tokens = np.array([[0, *chunk, 0]], dtype=np.int64)
    style_index = min(len(chunk), voice_pack.shape[0] - 1)
    style = voice_pack[style_index]
    if style.ndim == 1:
        style = style[None, :]
    output = session.run(None, {"tokens": tokens, "style": style, "speed": speed_array})
    return np.asarray(output[0], dtype=np.float32).reshape(-1)


def synthesize_mp3(
    text: str,
    voice_id: str,
    installed: InstalledTts,
    *,
    speed: float = 1.0,
) -> bytes:
    """Synthesize `text` locally with Kokoro ONNX into MP3 bytes."""
    chunks = _prepare_chunks(text, voice_id, installed)
    session = _get_session(installed)
    voice_pack = _get_voice_pack(installed, voice_id)
    speed_array = np.array([_clamp_speed(speed)], dtype=np.float32)
    segments: list[np.ndarray[Any, Any]] = []
    pause = np.zeros(_PAUSE_SAMPLES, dtype=np.float32)
    for idx, chunk in enumerate(chunks):
        wav = _run_chunk(session, voice_pack, chunk, speed_array)
        if idx > 0:
            segments.append(pause)
        segments.append(wav)
    combined = np.concatenate(segments) if len(segments) > 1 else segments[0]
    return encode_mp3(combined, sample_rate=SAMPLE_RATE)


async def _ensure_installed(model: LocalTtsModel, downloads: LocalTtsDownloads) -> InstalledTts:
    installed = on_disk(model)
    if installed is not None:
        return installed
    downloads.start(model)
    error = await downloads.downloaded(model)
    if error is not None:
        raise error
    installed = on_disk(model)
    if installed is None:
        raise LocalTtsUnavailable(
            f"{model.name} is still preparing. Try playing the memo again in a moment."
        )
    return installed


async def speak(
    text: str,
    voice_id: str,
    model: LocalTtsModel,
    downloads: LocalTtsDownloads,
    *,
    speed: float = 1.0,
) -> bytes:
    """Ensure `model` is downloaded on disk, then synthesize `text` as MP3 bytes."""
    installed = await _ensure_installed(model, downloads)
    try:
        return await asyncio.to_thread(synthesize_mp3, text, voice_id, installed, speed=speed)
    except LocalTtsUnavailable:
        raise
    except Exception as error:
        logger.warning("Local TTS synthesis failed: %s", error)
        raise LocalTtsUnavailable(
            "Atlas's local voice couldn't speak that memo. Try again or switch voice in Settings."
        ) from error


async def speak_pcm_stream(
    text: str,
    voice_id: str,
    model: LocalTtsModel,
    downloads: LocalTtsDownloads,
    *,
    speed: float = 1.0,
) -> AsyncIterator[bytes]:
    """Ensure `model` is downloaded on disk, then stream 24 kHz mono Int16 PCM chunk-by-chunk."""
    installed = await _ensure_installed(model, downloads)
    try:
        chunks = await asyncio.to_thread(_prepare_chunks, text, voice_id, installed)
        session = await asyncio.to_thread(_get_session, installed)
        voice_pack = await asyncio.to_thread(_get_voice_pack, installed, voice_id)
        speed_array = np.array([_clamp_speed(speed)], dtype=np.float32)
        for idx, chunk in enumerate(chunks):
            wav = await asyncio.to_thread(_run_chunk, session, voice_pack, chunk, speed_array)
            if idx > 0:
                yield _PCM_PAUSE_BYTES
            yield _float32_to_pcm16(wav)
    except LocalTtsUnavailable:
        raise
    except Exception as error:
        logger.warning("Local streaming TTS synthesis failed: %s", error)
        raise LocalTtsUnavailable(
            "Atlas's local voice couldn't speak right now. Try again or switch voice in Settings."
        ) from error
