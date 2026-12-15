"""The Traces' texts (`trace_texts`): each stored once, by the fingerprint of its words, scrubbed
of secrets first."""

import base64
import hashlib
import json
import os
import re
import sqlite3
from collections.abc import Callable
from typing import Any, NamedTuple, cast

from atlas.credential_values import generation, remember
from atlas.text_security import redact

type Json = dict[str, Any]

REF = "$text"
_SECRET_NAMES = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD)$")
_DATA_URL = re.compile(r"^data:([^;,]+);base64,(.*)$", re.DOTALL)


def secrets() -> list[str]:
    return [
        value
        for name, value in os.environ.items()
        if len(value) >= 8 and _SECRET_NAMES.search(name)
    ]


def scrubbed(text: str, known: list[str] | None = None) -> str:
    """`text` with every secret in it (`known`, by default the key file's) as [REDACTED]."""
    for secret in secrets() if known is None else known:
        remember(secret)
        text = text.replace(secret, "[REDACTED]")
    return redact(text)


def text_of(database: sqlite3.Connection, fingerprint: str) -> str:
    (text,) = database.execute(
        "SELECT text FROM trace_texts WHERE fingerprint = ?", (fingerprint,)
    ).fetchone()
    return str(text)


class Keeper:
    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        self.named: set[str] = set()
        self._secrets = secrets()
        for secret in self._secrets:
            remember(secret)

    def item(self, item: Json) -> Json:
        """One input item: a reasoning item exactly (its encrypted content goes back to the model
        as it came), any other scrubbed, its pictures and videos as their fingerprints."""
        written = json.dumps(item, ensure_ascii=False)
        if item.get("type") == "reasoning":
            return self.text(written, scrub=False)
        return self.text(written, prepare=lambda: json.dumps(_without_pictures(item)))

    def text(
        self, text: str, *, scrub: bool = True, prepare: Callable[[], str] | None = None
    ) -> Json:
        sent = _Sent(generation(), scrub, hashlib.sha256(text.encode()).hexdigest())
        known = _SEEN.get(sent)
        if (
            known is not None
            and self._database.execute(
                "SELECT 1 FROM trace_texts WHERE fingerprint = ?", (known,)
            ).fetchone()
        ):
            self.named.add(known)
            return {REF: known}
        stored = _STORED_TEXT.get(sent)
        if stored is None:
            stored = prepare() if prepare else text
            if scrub:
                stored = scrubbed(stored, self._secrets)
            _keep_scrubbed(sent, stored)
        fingerprint = hashlib.sha256(stored.encode()).hexdigest()
        self._database.execute(
            "INSERT OR IGNORE INTO trace_texts (fingerprint, text) VALUES (?, ?)",
            (fingerprint, stored),
        )
        if len(_SEEN) >= _SEEN_AT_MOST:
            _SEEN.clear()
        _SEEN[sent] = fingerprint
        self.named.add(fingerprint)
        return {REF: fingerprint}


class _Sent(NamedTuple):
    credentials_generation: int
    scrub: bool
    sha256: str


_SEEN: dict[_Sent, str] = {}
_SEEN_AT_MOST = 50_000
# Each text sent as it was stored, scrubbed, so the next profile sending it again (the same prompt
# and tools) skips the scrub.
_STORED_TEXT: dict[_Sent, str] = {}
_STORED_TEXT_AT_MOST = 8_000_000
_stored_text_size = 0


def _keep_scrubbed(sent: _Sent, stored: str) -> None:
    global _stored_text_size
    if _stored_text_size + len(stored) > _STORED_TEXT_AT_MOST:
        _STORED_TEXT.clear()
        _stored_text_size = 0
    if len(stored) <= _STORED_TEXT_AT_MOST:
        _STORED_TEXT[sent] = stored
        _stored_text_size += len(stored)


def _without_pictures(value: Any) -> Any:
    if isinstance(value, list):
        return [_without_pictures(each) for each in cast(list[Any], value)]
    if not isinstance(value, dict):
        return value
    part = cast(Json, value)
    if (scrubbed_part := _scrubbed_picture(part)) is not None:
        return scrubbed_part
    return {key: _without_pictures(each) for key, each in part.items()}


def _scrubbed_picture(part: Json) -> Json | None:
    inline = part.get("inline_data")
    if isinstance(inline, dict) and isinstance(cast(Json, inline).get("data"), str):
        # Gemini's inline data, a video or a picture.
        inline = cast(Json, inline)
        return {"inline_data": _kept_as(str(inline.get("mime_type")), str(inline["data"]))}
    camel_inline = part.get("inlineData")
    if isinstance(camel_inline, dict) and isinstance(cast(Json, camel_inline).get("data"), str):
        camel_inline = cast(Json, camel_inline)
        return {
            "inlineData": _kept_as(str(camel_inline.get("mimeType")), str(camel_inline["data"]))
        }
    source = part.get("source")
    if (
        part.get("type") == "image"
        and isinstance(source, dict)
        and cast(Json, source).get("type") == "base64"
        and isinstance(cast(Json, source).get("data"), str)
    ):
        source = cast(Json, source)
        return {
            "type": "image",
            "picture": _kept_as(str(source.get("media_type")), str(source["data"])),
        }
    url = part.get("image_url")
    found = (
        _DATA_URL.match(url) if part.get("type") == "input_image" and isinstance(url, str) else None
    )
    if found:
        return {
            "type": "input_image",
            "picture": _kept_as(found[1], found[2]),
            "detail": part.get("detail", "auto"),
        }
    return None


def _kept_as(media_type: str, encoded: str) -> Json:
    data = base64.b64decode(encoded)
    return {
        "media_type": media_type,
        "bytes": len(data),
        "fingerprint": hashlib.sha256(data).hexdigest(),
    }
