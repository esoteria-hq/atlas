"""POST /client/feedback: feedback notes with optional masked desktop/engine logs and device
diagnostics kept privately in the profile."""

import asyncio
import base64
import binascii
import json
import logging
import os
import re
import secrets
import sqlite3
import zlib
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas import config, debug_report, paths
from atlas.api.contracts.compatibility import CLIENT_VERSION_HEADER
from atlas.api.contracts.feedback import MAX_WORDS
from atlas.store import guest_feedback

logger = logging.getLogger(__name__)

MAX_FEEDBACK_BYTES = 10 * 1024 * 1024
KEPT_DIAGNOSTICS = 50
_GZIP = b"\x1f\x8b"
_VERSION = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")


class _DeviceDiagnostics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: str
    arch: str
    app_version: str
    electron_version: str | None = None
    chrome_version: str | None = None
    cpu_model: str | None = None
    cpu_cores: int = Field(ge=0)
    memory_gb: float = Field(ge=0)
    display_count: int = Field(ge=0)
    display_scales: list[float] = Field(default_factory=list[float])


class _ClientFeedbackBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    words: str = Field(max_length=MAX_WORDS)
    include_diagnostics: bool = False
    diagnostics: _DeviceDiagnostics | None = None
    desktop_log_gzip_b64: str | None = None


class _ClientFeedbackReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kept: bool
    diagnostics_included: bool
    diagnostics_id: str | None = None


def add_feedback_report_routes(
    app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]
) -> None:
    @app.post("/client/feedback")
    async def send_feedback(request: Request) -> _ClientFeedbackReceipt:
        raw = await _read_body(request)
        body = _parse_body(raw)
        words = body.words.strip()
        if not words:
            raise HTTPException(400, "Write a few words first.")
        now = clock()
        if not body.include_diagnostics:
            guest_feedback.tell_us(database, words, now=now.timestamp())
            logger.info(
                "kept feedback note for profile %s without diagnostics", config.profile_name()
            )
            return _ClientFeedbackReceipt(
                kept=True, diagnostics_included=False, diagnostics_id=None
            )

        gzipped_desktop = _decode_desktop_log(body.desktop_log_gzip_b64)
        version = request.headers.get(CLIENT_VERSION_HEADER, "")
        diagnostics_id = await asyncio.to_thread(
            _keep_diagnostics,
            now=now,
            version=version,
            diagnostics=body.diagnostics,
            gzipped_desktop=gzipped_desktop,
        )
        guest_feedback.tell_us(database, words, now=now.timestamp(), diagnostics_id=diagnostics_id)
        logger.info(
            "kept feedback note for profile %s with diagnostics %s",
            config.profile_name(),
            diagnostics_id,
        )
        return _ClientFeedbackReceipt(
            kept=True, diagnostics_included=True, diagnostics_id=diagnostics_id
        )


async def _read_body(request: Request) -> bytes:
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_FEEDBACK_BYTES:
            raise HTTPException(413, "Feedback payload is at most 10 MiB.")
    if not raw:
        raise HTTPException(400, "Feedback payload is empty.")
    return bytes(raw)


def _parse_body(raw: bytes) -> _ClientFeedbackBody:
    try:
        parsed: object = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(400, "Feedback payload must be JSON.") from error
    if not isinstance(parsed, dict):
        raise HTTPException(400, "Feedback payload must be a JSON object.")
    try:
        return _ClientFeedbackBody.model_validate(parsed)
    except ValidationError as error:
        raise HTTPException(400, "Feedback payload is not valid.") from error


def _decode_desktop_log(encoded: str | None) -> bytes | None:
    if not encoded:
        return None
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as error:
        raise HTTPException(400, "The desktop log must be base64-encoded gzip.") from error
    if len(decoded) > MAX_FEEDBACK_BYTES:
        raise HTTPException(413, "The desktop log is at most 10 MiB, gzipped.")
    if not decoded.startswith(_GZIP):
        raise HTTPException(400, "The desktop log must be gzipped.")
    return decoded


def _mask_diagnostics(
    diagnostics: _DeviceDiagnostics | None, key_file: Path
) -> dict[str, object] | None:
    if diagnostics is None:
        return None
    dumped = diagnostics.model_dump()
    return {
        key: debug_report.mask_text(value, key_file) if isinstance(value, str) else value
        for key, value in dumped.items()
    }


def _keep_diagnostics(
    *,
    now: datetime,
    version: str,
    diagnostics: _DeviceDiagnostics | None,
    gzipped_desktop: bytes | None,
) -> str:
    places = debug_report.Places.here()
    desktop_log: str | None = None
    if gzipped_desktop is not None:
        try:
            raw_desktop = debug_report.tail_of_gzip(gzipped_desktop)
        except zlib.error as error:
            raise HTTPException(400, "The desktop log must be valid gzip.") from error
        desktop_log = debug_report.mask_text(raw_desktop, places.key_file)
    raw_engine = debug_report.engine_log_tail(places.service_logs)
    engine_log = (
        debug_report.mask_text(raw_engine, places.key_file) if raw_engine is not None else None
    )
    payload = {
        "created_at": now.astimezone(UTC).isoformat(),
        "diagnostics": _mask_diagnostics(diagnostics, places.key_file),
        "desktop_log": desktop_log,
        "engine_log": engine_log,
    }
    encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    name = "-".join(
        (
            now.astimezone(UTC).strftime("%Y%m%dT%H%M%S%fZ"),
            secrets.token_hex(4),
            version if _VERSION.fullmatch(version) else "unknown",
        )
    )
    folder = paths.feedback_diagnostics_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)
    staged = folder / f"{name}.partial"
    try:
        _write_private(staged, encoded)
        os.replace(staged, folder / f"{name}.json")
    finally:
        staged.unlink(missing_ok=True)
    if KEPT_DIAGNOSTICS > 0:
        for old in sorted(folder.glob("*.json"))[:-KEPT_DIAGNOSTICS]:
            old.unlink(missing_ok=True)
    return name


def _write_private(path: Path, body: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(body)
        file.flush()
        os.fsync(file.fileno())
