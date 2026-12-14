"""Tests for pinned local Tesseract OCR model lookup, download verification, and fail-open."""

import hashlib
from pathlib import Path

import httpx
import pytest

from atlas import ocr_models


def test_local_tessdata_respects_env_override_and_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    custom = tmp_path / "custom-tessdata"
    custom.mkdir()
    (custom / "eng.traineddata").write_bytes(b"fake")

    monkeypatch.setenv("ATLAS_OCR_TESSDATA", str(custom))
    assert ocr_models.local_tessdata_dir() == custom
    assert ocr_models.ensure_tessdata() == custom

    monkeypatch.setenv("ATLAS_OCR_TESSDATA", "off")
    assert ocr_models.local_tessdata_dir() is None
    assert ocr_models.ensure_tessdata() is None


def test_ensure_tessdata_downloads_verifies_and_caches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = b"tesseract-eng-traineddata-sample"
    pin = ocr_models.PinnedTessdata(
        filename="eng.traineddata",
        url="https://example.invalid/eng.traineddata",
        size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    monkeypatch.setattr(ocr_models, "ENG_TRAINEDDATA", pin)
    monkeypatch.delenv("ATLAS_OCR_TESSDATA", raising=False)

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert str(request.url) == pin.url
        return httpx.Response(200, content=payload)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first = ocr_models.ensure_tessdata(client=client)
        second = ocr_models.ensure_tessdata(client=client)

    assert first is not None and first == second
    assert (first / "eng.traineddata").read_bytes() == payload
    assert calls == 1


def test_ensure_tessdata_rejects_bad_checksum_and_fails_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = b"corrupted-bytes"
    pin = ocr_models.PinnedTessdata(
        filename="eng.traineddata",
        url="https://example.invalid/eng.traineddata",
        size=len(payload),
        sha256="0" * 64,
    )
    monkeypatch.setattr(ocr_models, "ENG_TRAINEDDATA", pin)
    monkeypatch.delenv("ATLAS_OCR_TESSDATA", raising=False)

    with httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, content=payload))
    ) as client:
        assert ocr_models.ensure_tessdata(client=client) is None

    assert not (ocr_models.tessdata_dir() / "eng.traineddata").exists()


def test_ensure_tessdata_fails_open_when_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ATLAS_OCR_TESSDATA", raising=False)
    # Autouse fixture `no_ocr_model_downloads` simulates offline network.
    assert ocr_models.ensure_tessdata() is None
