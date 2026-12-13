"""Local Kokoro-82M ONNX TTS: pinned SHA-256 download with progress/cancel/delete, pure-Python
Apache-2.0 phonemizer over misaki lexicons, chunked synthesis, and PyAV MP3 encoding."""

import asyncio
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from atlas import local_tts
from atlas.tts_models import KOKORO_82M, LocalTtsModel, PinnedTtsFile


def _tiny_model(payloads: dict[str, bytes]) -> LocalTtsModel:
    def pin(name: str) -> PinnedTtsFile:
        raw = payloads[name]
        return PinnedTtsFile(
            name=name,
            url=f"https://models.example/{name}",
            size=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
        )

    return replace(
        KOKORO_82M,
        weights=pin("kokoro-v1.0.int8.onnx"),
        voices_file=pin("voices-v1.0.bin"),
        lexicons=(
            pin("us_gold.json"),
            pin("us_silver.json"),
            pin("gb_gold.json"),
            pin("gb_silver.json"),
        ),
    )


def _sample_payloads() -> dict[str, bytes]:
    gold = json.dumps(
        {
            "hello": "həlˈO",
            "world": "wˈɜɹld",
            "nine": "nˈIn",
            "thirty": "θˈɜɹɾi",
            "meeting": "mˈiɾɪŋ",
            "call": "kˈɔl",
            "at": "ˈæt",
            "read": {"DEFAULT": "ɹˈid", "VBD": "ɹˈɛd"},
            "dollars": "dˈɑlɚz",
            "twenty": "twˈɛnti",
            "five": "fˈIv",
            "and": "ænd",
            "cents": "sˈɛnts",
            "fifty": "fˈɪfti",
        }
    ).encode()
    silver = json.dumps({"schedule": "skˈɛʤˌul"}).encode()
    return {
        "kokoro-v1.0.int8.onnx": b"fake-onnx-weights",
        "voices-v1.0.bin": b"fake-voices-pack",
        "us_gold.json": gold,
        "us_silver.json": silver,
        "gb_gold.json": gold,
        "gb_silver.json": silver,
    }


def test_phonemizer_handles_lexicon_numbers_currency_and_oov_words() -> None:
    lexicon = {
        "hello": "həlˈO",
        "meeting": "mˈiɾɪŋ",
        "at": "ˈæt",
        "nine": "nˈIn",
        "thirty": "θˈɜɹɾi",
        "for": "fɔɹ",
        "twenty": "twˈɛnti",
        "five": "fˈIv",
        "dollars": "dˈɑlɚz",
        "read": {"DEFAULT": "ɹˈid", "VBD": "ɹˈɛd"},
    }
    phonemizer = local_tts.KokoroPhonemizer(lexicon, {})

    phonemes = phonemizer.phonemize("Hello! Meeting at 9:30 for $25 — read Esoteria.")

    assert "həlˈO" in phonemes
    assert "mˈiɾɪŋ" in phonemes
    assert "nˈIn" in phonemes and "θˈɜɹɾi" in phonemes
    assert "twˈɛnti" in phonemes and "fˈIv" in phonemes and "dˈɑlɚz" in phonemes
    assert "ɹˈid" in phonemes
    token_chunks = phonemizer.tokenize_chunks(phonemes)
    assert token_chunks
    assert all(1 <= len(chunk) <= local_tts.MAX_PHONEME_TOKENS for chunk in token_chunks)
    assert all(
        all(tok in local_tts.KOKORO_VOCAB.values() for tok in chunk) for chunk in token_chunks
    )


def test_phonemizer_splits_long_stretches_within_kokoro_token_budget() -> None:
    phonemizer = local_tts.KokoroPhonemizer({"hello": "həlˈO", "world": "wˈɜɹld"}, {})
    long_text = "Hello world, this is a long sentence. " * 40

    chunks = phonemizer.tokenize_chunks(phonemizer.phonemize(long_text))

    assert len(chunks) >= 2
    assert all(1 <= len(chunk) <= local_tts.MAX_PHONEME_TOKENS for chunk in chunks)


def test_local_tts_downloads_verifies_checksum_and_deletes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payloads = _sample_payloads()
    model = _tiny_model(payloads)

    def serve(request: httpx.Request) -> httpx.Response:
        name = Path(request.url.path).name
        return httpx.Response(200, content=payloads[name])

    client = httpx.AsyncClient(transport=httpx.MockTransport(serve))
    downloads = local_tts.LocalTtsDownloads()
    assert downloads.state(model) == "missing"

    async def run() -> None:
        downloads.start(model, http=client)
        err = await downloads.downloaded(model)
        assert err is None
        assert downloads.state(model) == "installed"
        assert local_tts.on_disk(model) is not None
        await downloads.delete(model)
        assert downloads.state(model) == "missing"
        assert local_tts.on_disk(model) is None

    asyncio.run(run())


def test_local_tts_rejects_corrupted_download_without_leaving_file() -> None:
    payloads = _sample_payloads()
    model = _tiny_model(payloads)

    def corrupt(request: httpx.Request) -> httpx.Response:
        name = Path(request.url.path).name
        if name == "kokoro-v1.0.int8.onnx":
            return httpx.Response(200, content=b"tampered-bytes")
        return httpx.Response(200, content=payloads[name])

    client = httpx.AsyncClient(transport=httpx.MockTransport(corrupt))
    with pytest.raises(local_tts.BadCopy):
        asyncio.run(local_tts.install(model, http=client))
    assert local_tts.on_disk(model) is None


def test_encode_mp3_produces_valid_mpeg_stream_from_float_pcm() -> None:
    samples = np.sin(np.linspace(0, 440 * 2 * np.pi * 0.25, 6000, dtype=np.float32)) * 0.3

    mp3 = local_tts.encode_mp3(samples, sample_rate=24000)

    assert len(mp3) > 500
    assert mp3.startswith(b"ID3") or mp3[:2] in (b"\xff\xfb", b"\xff\xf3")


def test_synthesize_mp3_runs_onnx_session_and_encodes_audio(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    payloads = _sample_payloads()
    voices_path = tmp_path / "voices-v1.0.bin"
    with voices_path.open("wb") as handle:
        np.savez(handle, af_heart=np.zeros((510, 1, 256), dtype=np.float32))
    weights_path = tmp_path / "kokoro-v1.0.int8.onnx"
    weights_path.write_bytes(b"fake")
    for name in ("us_gold.json", "us_silver.json", "gb_gold.json", "gb_silver.json"):
        (tmp_path / name).write_bytes(payloads[name])

    seen_calls: list[dict[str, Any]] = []

    class FakeSession:
        def run(self, _outputs: Any, feeds: dict[str, Any]) -> list[np.ndarray[Any, Any]]:
            seen_calls.append(feeds)
            t = np.linspace(0, 0.2, 4800, dtype=np.float32)
            return [np.sin(2 * np.pi * 440 * t) * 0.2]

    def _load_fake(_path: Path) -> FakeSession:
        return FakeSession()

    monkeypatch.setattr(local_tts, "_load_session", _load_fake)
    installed = local_tts.InstalledTts(
        model_id="kokoro-82m-onnx",
        folder=tmp_path,
        weights=weights_path,
        voices_file=voices_path,
    )

    audio = local_tts.synthesize_mp3("Hello world.", "af_heart", installed)

    assert len(seen_calls) == 1
    assert seen_calls[0]["tokens"].dtype == np.int64
    assert seen_calls[0]["tokens"][0, 0] == 0
    assert seen_calls[0]["tokens"][0, -1] == 0
    assert seen_calls[0]["style"].shape == (1, 256)
    assert len(audio) > 500
