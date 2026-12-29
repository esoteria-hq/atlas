"""Tests for pinned local Tesseract OCR model lookup, download verification, and fail-open."""

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Any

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


@pytest.mark.parametrize("case", ["ok", "bad_checksum", "http_error"])
def test_ensure_tessdata_closes_temp_file_before_replace_or_unlink(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = b"tesseract-eng-traineddata-sample"
    pin = ocr_models.PinnedTessdata(
        filename="eng.traineddata",
        url="https://example.invalid/eng.traineddata",
        size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest() if case == "ok" else "0" * 64,
    )
    monkeypatch.setattr(ocr_models, "ENG_TRAINEDDATA", pin)
    monkeypatch.delenv("ATLAS_OCR_TESSDATA", raising=False)

    open_handles: dict[Path, Any] = {}
    real_named_tmp: Any = tempfile.NamedTemporaryFile
    real_replace = os.replace
    real_unlink = Path.unlink

    def tracked_named_tmp(*args: Any, **kwargs: Any) -> Any:
        handle = real_named_tmp(*args, **kwargs)
        open_handles[Path(handle.name)] = handle
        return handle

    def assert_closed(path: Path) -> None:
        handle = open_handles.get(path)
        if handle is not None and not handle.closed:
            raise PermissionError(f"cannot touch open file on Windows: {path}")

    def guarded_replace(src: Any, dst: Any) -> None:
        assert_closed(Path(src))
        real_replace(src, dst)

    def guarded_unlink(self: Path, missing_ok: bool = False) -> None:
        assert_closed(self)
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(ocr_models.tempfile, "NamedTemporaryFile", tracked_named_tmp)
    monkeypatch.setattr(ocr_models.os, "replace", guarded_replace)
    monkeypatch.setattr(Path, "unlink", guarded_unlink)

    def respond(_: httpx.Request) -> httpx.Response:
        if case == "http_error":
            return httpx.Response(503)
        return httpx.Response(200, content=payload)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = ocr_models.ensure_tessdata(client=client)

    if case == "ok":
        assert result == ocr_models.tessdata_dir()
        assert (ocr_models.tessdata_dir() / "eng.traineddata").read_bytes() == payload
    else:
        assert result is None
        assert not (ocr_models.tessdata_dir() / "eng.traineddata").exists()
        assert not list(ocr_models.tessdata_dir().glob(".eng-*"))
