"""Local Kokoro-82M ONNX text-to-speech on this computer: pinned SHA-256 downloads into
`models/tts/<model_id>/`, pure-Python Apache-2.0 phonemization over `hexgrad/misaki` lexicons,
lazy ONNX Runtime CPU synthesis, and PyAV MP3 encoding."""

import asyncio
import hashlib
import importlib
import io
import json
import logging
import os
import re
import shutil
import tempfile
import threading
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, nullcontext, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

import av
import httpx
import numpy as np

from atlas import paths, tts_models
from atlas.file_locks import LockFile
from atlas.tts_models import LocalTtsModel, PinnedTtsFile, TtsAccent

logger = logging.getLogger(__name__)

type TtsDownloadState = Literal["installed", "downloading", "missing", "failed"]
type Progress = Callable[[int, int], None]

SAMPLE_RATE = 24_000
MAX_PHONEME_TOKENS = 450
_PAUSE_SAMPLES = int(SAMPLE_RATE * 0.12)

KOKORO_VOCAB: dict[str, int] = {
    ";": 1,
    ":": 2,
    ",": 3,
    ".": 4,
    "!": 5,
    "?": 6,
    "—": 9,
    "…": 10,
    '"': 11,
    "(": 12,
    ")": 13,
    "“": 14,
    "”": 15,
    " ": 16,
    "̃": 17,
    "ʣ": 18,
    "ʥ": 19,
    "ʦ": 20,
    "ʨ": 21,
    "ᵝ": 22,
    "ꭧ": 23,
    "A": 24,
    "I": 25,
    "O": 31,
    "Q": 33,
    "S": 35,
    "T": 36,
    "W": 39,
    "Y": 41,
    "ᵊ": 42,
    "a": 43,
    "b": 44,
    "c": 45,
    "d": 46,
    "e": 47,
    "f": 48,
    "h": 50,
    "i": 51,
    "j": 52,
    "k": 53,
    "l": 54,
    "m": 55,
    "n": 56,
    "o": 57,
    "p": 58,
    "q": 59,
    "r": 60,
    "s": 61,
    "t": 62,
    "u": 63,
    "v": 64,
    "w": 65,
    "x": 66,
    "y": 67,
    "z": 68,
    "ɑ": 69,
    "ɐ": 70,
    "ɒ": 71,
    "æ": 72,
    "β": 75,
    "ɔ": 76,
    "ɕ": 77,
    "ç": 78,
    "ɖ": 80,
    "ð": 81,
    "ʤ": 82,
    "ə": 83,
    "ɚ": 85,
    "ɛ": 86,
    "ɜ": 87,
    "ɟ": 90,
    "ɡ": 92,
    "ɥ": 99,
    "ɨ": 101,
    "ɪ": 102,
    "ʝ": 103,
    "ɯ": 110,
    "ɰ": 111,
    "ŋ": 112,
    "ɳ": 113,
    "ɲ": 114,
    "ɴ": 115,
    "ø": 116,
    "ɸ": 118,
    "θ": 119,
    "œ": 120,
    "ɹ": 123,
    "ɾ": 125,
    "ɻ": 126,
    "ʁ": 128,
    "ɽ": 129,
    "ʂ": 130,
    "ʃ": 131,
    "ʈ": 132,
    "ʧ": 133,
    "ʊ": 135,
    "ʋ": 136,
    "ʌ": 138,
    "ɣ": 139,
    "ɤ": 140,
    "χ": 142,
    "ʎ": 143,
    "ʒ": 147,
    "ʔ": 148,
    "ˈ": 156,
    "ˌ": 157,
    "ː": 158,
    "ʰ": 162,
    "ʲ": 164,
    "↓": 169,
    "→": 171,
    "↗": 172,
    "↘": 173,
    "ᵻ": 177,
}

_BREAK_IDS = frozenset({1, 2, 3, 4, 5, 6, 9, 10, 16})
_SENTENCE_BREAK_IDS = frozenset({4, 5, 6, 10})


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


def _folder(model: LocalTtsModel) -> Path:
    return paths.atlas_home() / "models" / "tts" / model.id


def _present(pinned: PinnedTtsFile, target: Path) -> bool:
    try:
        return target.is_file() and target.stat().st_size == pinned.size
    except OSError:
        return False


def on_disk(model: LocalTtsModel) -> InstalledTts | None:
    """The installed TTS files when every pinned asset is complete on disk; else None."""
    folder = _folder(model)
    if all(_present(pinned, folder / pinned.name) for pinned in model.files):
        return InstalledTts(
            model_id=model.id,
            folder=folder,
            weights=folder / model.weights.name,
            voices_file=folder / model.voices_file.name,
        )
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
    return InstalledTts(
        model_id=model.id,
        folder=folder,
        weights=folder / model.weights.name,
        voices_file=folder / model.voices_file.name,
    )


class LocalTtsDownloads:
    """Live download state for built-in local TTS models in this engine."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[LocalTtsUnavailable | None]] = {}
        self._progress: dict[str, tuple[int, int]] = {}
        self._failed: set[str] = set()
        self._stopped: set[str] = set()

    def state(self, model: LocalTtsModel) -> TtsDownloadState:
        if on_disk(model) is not None:
            return "installed"
        task = self._tasks.get(model.id)
        if task is not None and not task.done():
            return "downloading"
        return "failed" if model.id in self._failed else "missing"

    def progress(self, model: LocalTtsModel) -> tuple[int, int] | None:
        task = self._tasks.get(model.id)
        if task is not None and not task.done():
            return self._progress.get(model.id)
        return None

    def prefetch(self, model: LocalTtsModel) -> None:
        """Start downloading `model` silently unless already installed, running, failed, or
        explicitly cancelled by the user."""
        if model.id in self._stopped or model.id in self._failed:
            return
        self.start(model)

    def start(self, model: LocalTtsModel, *, http: httpx.AsyncClient | None = None) -> None:
        self._stopped.discard(model.id)
        if on_disk(model) is not None:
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


# ---------------------------------------------------------------------------
# Pure-Python Apache-2.0 English text normalization & Kokoro IPA phonemizer
# ---------------------------------------------------------------------------

_ONES = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_ORDINAL_IRREGULAR = {
    "one": "first",
    "two": "second",
    "three": "third",
    "five": "fifth",
    "eight": "eighth",
    "nine": "ninth",
    "twelve": "twelfth",
}
_ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bMr\."), "Mister"),
    (re.compile(r"\bMrs\."), "Missus"),
    (re.compile(r"\bMs\."), "Miz"),
    (re.compile(r"\bDr\."), "Doctor"),
    (re.compile(r"\bSt\."), "Saint"),
    (re.compile(r"\bvs\.", re.I), "versus"),
    (re.compile(r"\betc\.", re.I), "etcetera"),
    (re.compile(r"\be\.g\.", re.I), "for example"),
    (re.compile(r"\bi\.e\.", re.I), "that is"),
)
_CURRENCY = re.compile(r"\$(\d[\d,]*)(?:\.(\d{1,2}))?\b")
_TIME = re.compile(r"\b(\d{1,2}):(\d{2})(?:\s*(am|pm|a\.m\.|p\.m\.))?\b", re.I)
_PERCENT = re.compile(r"\b(\d[\d,]*(?:\.\d+)?)%")
_ORDINAL = re.compile(r"\b(\d+)(st|nd|rd|th)\b", re.I)
_DECIMAL = re.compile(r"\b(\d[\d,]*)\.(\d+)\b")
_INTEGER = re.compile(r"\b(\d[\d,]*)\b")
_TOKEN = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*|[;:,.\-!?—…\"()“”]")

_DIGRAPH_IPA: tuple[tuple[str, str], ...] = (
    ("tion", "ʃən"),
    ("sion", "ʒən"),
    ("ough", "oʊ"),
    ("igh", "I"),
    ("tch", "ʧ"),
    ("ch", "ʧ"),
    ("sh", "ʃ"),
    ("th", "θ"),
    ("ph", "f"),
    ("ng", "ŋ"),
    ("qu", "kw"),
    ("ck", "k"),
    ("ee", "i"),
    ("oo", "u"),
    ("ea", "i"),
    ("ai", "A"),
    ("ay", "A"),
    ("oa", "O"),
    ("ou", "W"),
    ("ow", "O"),
    ("oi", "Y"),
    ("oy", "Y"),
    ("au", "ɔ"),
    ("aw", "ɔ"),
    ("ar", "ɑɹ"),
    ("er", "ɚ"),
    ("ir", "ɜɹ"),
    ("or", "ɔɹ"),
    ("ur", "ɜɹ"),
)
_LETTER_IPA: dict[str, str] = {
    "a": "æ",
    "b": "b",
    "c": "k",
    "d": "d",
    "e": "ɛ",
    "f": "f",
    "g": "ɡ",
    "h": "h",
    "i": "ɪ",
    "j": "ʤ",
    "k": "k",
    "l": "l",
    "m": "m",
    "n": "n",
    "o": "ɑ",
    "p": "p",
    "q": "k",
    "r": "ɹ",
    "s": "s",
    "t": "t",
    "u": "ʌ",
    "v": "v",
    "w": "w",
    "x": "ks",
    "y": "j",
    "z": "z",
}
_LETTER_NAMES: dict[str, str] = {
    "a": "A",
    "b": "bi",
    "c": "si",
    "d": "di",
    "e": "i",
    "f": "ɛf",
    "g": "ʤi",
    "h": "Aʧ",
    "i": "I",
    "j": "ʤA",
    "k": "kA",
    "l": "ɛl",
    "m": "ɛm",
    "n": "ɛn",
    "o": "O",
    "p": "pi",
    "q": "kju",
    "r": "ɑɹ",
    "s": "ɛs",
    "t": "ti",
    "u": "ju",
    "v": "vi",
    "w": "dʌbəlju",
    "x": "ɛks",
    "y": "wI",
    "z": "zi",
}


def _int_to_words(number: int) -> str:
    if number < 0:
        return f"minus {_int_to_words(-number)}"
    if number < 20:
        return _ONES[number]
    if number < 100:
        tens, rem = divmod(number, 10)
        return _TENS[tens] if rem == 0 else f"{_TENS[tens]} {_ONES[rem]}"
    if number < 1000:
        hundreds, rem = divmod(number, 100)
        head = f"{_ONES[hundreds]} hundred"
        return head if rem == 0 else f"{head} {_int_to_words(rem)}"
    for scale, label in ((1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand")):
        if number >= scale:
            major, rem = divmod(number, scale)
            head = f"{_int_to_words(major)} {label}"
            return head if rem == 0 else f"{head} {_int_to_words(rem)}"
    return " ".join(_ONES[int(digit)] for digit in str(number))


def _ordinal_words(number: int) -> str:
    words = _int_to_words(number).split()
    last = words[-1]
    if last in _ORDINAL_IRREGULAR:
        words[-1] = _ORDINAL_IRREGULAR[last]
    elif last.endswith("y"):
        words[-1] = f"{last[:-1]}ieth"
    else:
        words[-1] = f"{last}th"
    return " ".join(words)


def _normalize_text(text: str) -> str:
    out = text.replace("’", "'").replace("‘", "'").replace("&", " and ")
    for pattern, replacement in _ABBREVIATIONS:
        out = pattern.sub(replacement, out)

    def _currency(match: re.Match[str]) -> str:
        dollars = int(match.group(1).replace(",", ""))
        cents_raw = match.group(2)
        unit = "dollar" if dollars == 1 else "dollars"
        spoken = f"{_int_to_words(dollars)} {unit}"
        if cents_raw:
            cents = int(cents_raw.ljust(2, "0"))
            if cents:
                cent_unit = "cent" if cents == 1 else "cents"
                spoken = f"{spoken} and {_int_to_words(cents)} {cent_unit}"
        return spoken

    def _time(match: re.Match[str]) -> str:
        hour = int(match.group(1))
        minute = int(match.group(2))
        suffix = match.group(3)
        parts = [_int_to_words(hour)]
        if minute == 0:
            if not suffix:
                parts.append("o'clock")
        elif minute < 10:
            parts.extend(["oh", _int_to_words(minute)])
        else:
            parts.append(_int_to_words(minute))
        if suffix:
            cleaned = suffix.lower().replace(".", "")
            parts.append("a m" if cleaned == "am" else "p m")
        return " ".join(parts)

    def _percent(match: re.Match[str]) -> str:
        raw = match.group(1).replace(",", "")
        if "." in raw:
            whole, frac = raw.split(".", 1)
            digits = " ".join(_ONES[int(ch)] for ch in frac)
            return f"{_int_to_words(int(whole))} point {digits} percent"
        return f"{_int_to_words(int(raw))} percent"

    def _ordinal(match: re.Match[str]) -> str:
        return _ordinal_words(int(match.group(1)))

    def _decimal(match: re.Match[str]) -> str:
        whole = int(match.group(1).replace(",", ""))
        frac = " ".join(_ONES[int(ch)] for ch in match.group(2))
        return f"{_int_to_words(whole)} point {frac}"

    def _integer(match: re.Match[str]) -> str:
        raw = match.group(1).replace(",", "")
        if len(raw) > 12:
            return " ".join(_ONES[int(ch)] for ch in raw)
        num = int(raw)
        if 1900 <= num <= 2099 and len(raw) == 4:
            hi, lo = divmod(num, 100)
            if lo == 0:
                return f"{_int_to_words(hi)} hundred"
            if hi == 20 and lo < 10:
                return f"two thousand {_int_to_words(lo)}"
            if lo < 10:
                return f"{_int_to_words(hi)} oh {_int_to_words(lo)}"
            return f"{_int_to_words(hi)} {_int_to_words(lo)}"
        return _int_to_words(num)

    out = _CURRENCY.sub(_currency, out)
    out = _TIME.sub(_time, out)
    out = _PERCENT.sub(_percent, out)
    out = _ORDINAL.sub(_ordinal, out)
    out = _DECIMAL.sub(_decimal, out)
    out = _INTEGER.sub(_integer, out)
    return out


def _lexicon_value(entry: Any) -> str | None:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        mapping = cast(dict[str, Any], entry)
        default = mapping.get("DEFAULT")
        if isinstance(default, str):
            return default
        for value in mapping.values():
            if isinstance(value, str):
                return value
    return None


def _fallback_ipa(word: str) -> str:
    if len(word) <= 4 and word.isupper():
        return " ".join(_LETTER_NAMES.get(ch, "") for ch in word.lower()).strip()
    lower = word.lower().replace("'", "")
    if lower.endswith("e") and len(lower) > 3 and lower[-2] not in "aeiou":
        lower = lower[:-1]
    out: list[str] = []
    idx = 0
    while idx < len(lower):
        matched = False
        for grapheme, ipa in _DIGRAPH_IPA:
            if lower.startswith(grapheme, idx):
                out.append(ipa)
                idx += len(grapheme)
                matched = True
                break
        if matched:
            continue
        out.append(_LETTER_IPA.get(lower[idx], ""))
        idx += 1
    return "".join(out)


class KokoroPhonemizer:
    """Converts English text into Kokoro's 114-symbol IPA string and bounded token chunks."""

    def __init__(self, gold: dict[str, Any], silver: dict[str, Any]) -> None:
        self._gold = gold
        self._silver = silver

    def _lookup(self, word: str) -> str | None:
        for table in (self._gold, self._silver):
            if word in table and (found := _lexicon_value(table[word])) is not None:
                return found
            low = word.lower()
            if low in table and (found := _lexicon_value(table[low])) is not None:
                return found
        return None

    def _word_to_ipa(self, word: str) -> str:
        if (direct := self._lookup(word)) is not None:
            return direct
        low = word.lower()
        if low.endswith("'s") and len(low) > 2:
            stem = self._lookup(low[:-2])
            if stem is not None:
                suffix = "s" if stem[-1:] in "ptkfθ" else "z"
                return f"{stem}{suffix}"
        for ending, ipa_suffix in (
            ("ing", "ɪŋ"),
            ("ly", "li"),
            ("ed", "d"),
            ("es", "z"),
            ("s", "z"),
        ):
            if low.endswith(ending) and len(low) > len(ending) + 2:
                stem = self._lookup(low[: -len(ending)])
                if stem is not None:
                    return f"{stem}{ipa_suffix}"
        return _fallback_ipa(word)

    def phonemize(self, text: str) -> str:
        normalized = _normalize_text(text)
        parts: list[str] = []
        for match in _TOKEN.finditer(normalized):
            tok = match.group(0)
            if tok == "-":
                parts.append(" ")
            elif tok in KOKORO_VOCAB:
                if parts and parts[-1] == " ":
                    parts.pop()
                parts.append(tok)
                if tok in ";:,.!?—…":
                    parts.append(" ")
            else:
                ipa = self._word_to_ipa(tok)
                if ipa:
                    if parts and parts[-1] not in (" ", "(", '"', "“"):
                        parts.append(" ")
                    parts.append(ipa)
        return "".join(parts).strip()

    def tokenize_chunks(self, phonemes: str) -> list[list[int]]:
        """Map IPA string to Kokoro vocab IDs and split cleanly within `MAX_PHONEME_TOKENS`."""
        ids = [KOKORO_VOCAB[ch] for ch in phonemes if ch in KOKORO_VOCAB]
        if not ids:
            return []
        chunks: list[list[int]] = []
        start = 0
        while start < len(ids):
            if len(ids) - start <= MAX_PHONEME_TOKENS:
                chunk = ids[start:]
                if chunk:
                    chunks.append(chunk)
                break
            window = ids[start : start + MAX_PHONEME_TOKENS]
            split = _find_split(window)
            chunk = ids[start : start + split]
            if chunk:
                chunks.append(chunk)
            start += split
            while start < len(ids) and ids[start] == KOKORO_VOCAB[" "]:
                start += 1
        return chunks


def _find_split(window: list[int]) -> int:
    for idx in range(len(window) - 1, max(0, len(window) // 2), -1):
        if window[idx] in _SENTENCE_BREAK_IDS:
            return idx + 1
    for idx in range(len(window) - 1, max(0, len(window) // 3), -1):
        if window[idx] in _BREAK_IDS:
            return idx + 1
    return len(window)


# ---------------------------------------------------------------------------
# Lazy ONNX Runtime session, voice pack & PyAV MP3 encoder
# ---------------------------------------------------------------------------

_CACHE_LOCK = threading.Lock()
_SESSIONS: dict[str, Any] = {}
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
        session = _SESSIONS.get(installed.model_id)
        if session is None:
            session = _load_session(installed.weights)
            _SESSIONS[installed.model_id] = session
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


def synthesize_mp3(text: str, voice_id: str, installed: InstalledTts) -> bytes:
    """Synthesize `text` locally with Kokoro ONNX into MP3 bytes."""
    voice_meta = tts_models.local_voice(voice_id)
    accent: TtsAccent = voice_meta.accent if voice_meta and voice_meta.accent else "us"
    phonemizer = _get_phonemizer(installed, accent)
    chunks = phonemizer.tokenize_chunks(phonemizer.phonemize(text))
    if not chunks:
        raise LocalTtsUnavailable("There were no speakable words in that voice memo.")
    session = _get_session(installed)
    voice_pack = _get_voice_pack(installed, voice_id)
    speed = np.array([1.0], dtype=np.float32)
    segments: list[np.ndarray[Any, Any]] = []
    pause = np.zeros(_PAUSE_SAMPLES, dtype=np.float32)
    for idx, chunk in enumerate(chunks):
        tokens = np.array([[0, *chunk, 0]], dtype=np.int64)
        style_index = min(len(chunk), voice_pack.shape[0] - 1)
        style = voice_pack[style_index]
        if style.ndim == 1:
            style = style[None, :]
        output = session.run(None, {"tokens": tokens, "style": style, "speed": speed})
        wav = np.asarray(output[0], dtype=np.float32).reshape(-1)
        if idx > 0:
            segments.append(pause)
        segments.append(wav)
    combined = np.concatenate(segments) if len(segments) > 1 else segments[0]
    return encode_mp3(combined, sample_rate=SAMPLE_RATE)


async def speak(
    text: str,
    voice_id: str,
    model: LocalTtsModel,
    downloads: LocalTtsDownloads,
) -> bytes:
    """Ensure `model` is downloaded on disk, then synthesize `text` as MP3 bytes."""
    installed = on_disk(model)
    if installed is None:
        downloads.start(model)
        error = await downloads.downloaded(model)
        if error is not None:
            raise error
        installed = on_disk(model)
        if installed is None:
            raise LocalTtsUnavailable(
                f"{model.name} is still preparing. Try playing the memo again in a moment."
            )
    try:
        return await asyncio.to_thread(synthesize_mp3, text, voice_id, installed)
    except LocalTtsUnavailable:
        raise
    except Exception as error:
        logger.warning("Local TTS synthesis failed: %s", error)
        raise LocalTtsUnavailable(
            "Atlas's local voice couldn't speak that memo. Try again or switch voice in Settings."
        ) from error
