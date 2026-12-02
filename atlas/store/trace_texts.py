"""The Traces' texts (`trace_texts`): each stored once, by the fingerprint of its words, scrubbed
of secrets first (`text_security.redact`, and every key-file value in the environment), nothing
else masked. Whoever stores one names it (`Keeper.named`), so a text goes only when nothing names
it any more."""

import base64
import hashlib
import json
import os
import re
import sqlite3
from collections.abc import Callable
from typing import Any, cast

from atlas.credential_values import generation, remember
from atlas.text_security import redact

type Json = dict[str, Any]

# How a stored body names a text: {"$text": <fingerprint>}.
REF = "$text"
# Environment variables that hold the key file's secrets, whose values are scrubbed wherever
# they appear.
_SECRET_NAMES = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD)$")
_DATA_URL = re.compile(r"^data:([^;,]+);base64,(.*)$", re.DOTALL)


def secrets() -> list[str]:
    """The key file's secrets, as the environment holds them."""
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
    """A stored text, by its fingerprint."""
    (text,) = database.execute(
        "SELECT text FROM trace_texts WHERE fingerprint = ?", (fingerprint,)
    ).fetchone()
    return str(text)


class Keeper:
    """Stores one request's texts. The history resent on every call is scrubbed once: a text seen
    before is found by the fingerprint of what was sent (`_SEEN`), while its row is still there."""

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
        sent = (generation(), scrub, hashlib.sha256(text.encode()).hexdigest())
        known = _SEEN.get(sent)
        if (
            known is not None
            and self._database.execute(
                "SELECT 1 FROM trace_texts WHERE fingerprint = ?", (known,)
            ).fetchone()
        ):
            self.named.add(known)
            return {REF: known}
        stored = _SCRUBBED.get(sent)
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


# Cache identities include the known-credential revision and whether scrubbing was required.
_SEEN: dict[tuple[int, bool, str], str] = {}
_SEEN_AT_MOST = 50_000
# The last texts as stored, by the same identity, for a database without their rows: a new
# profile's first request sends the same system prompt and tools as the last profile's, and
# scrubbing them again was a tenth of a chat turn. Held to `_SCRUBBED_AT_MOST` characters.
_SCRUBBED: dict[tuple[int, bool, str], str] = {}
_SCRUBBED_AT_MOST = 8_000_000
_scrubbed_size = 0


def _keep_scrubbed(sent: tuple[int, bool, str], stored: str) -> None:
    global _scrubbed_size
    if _scrubbed_size + len(stored) > _SCRUBBED_AT_MOST:
        _SCRUBBED.clear()
        _scrubbed_size = 0
    if len(stored) <= _SCRUBBED_AT_MOST:
        _SCRUBBED[sent] = stored
        _scrubbed_size += len(stored)


def _without_pictures(value: Any) -> Any:
    if isinstance(value, list):
        return [_without_pictures(each) for each in cast(list[Any], value)]
    if not isinstance(value, dict):
        return value
    part = cast(Json, value)
    inline = part.get("inline_data")
    if isinstance(inline, dict) and isinstance(cast(Json, inline).get("data"), str):
        # Gemini's inline data, a video or a picture (`gemini_transport`).
        inline = cast(Json, inline)
        return {"inline_data": _kept_as(str(inline.get("mime_type")), str(inline["data"]))}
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
    return {key: _without_pictures(each) for key, each in part.items()}


def _kept_as(media_type: str, encoded: str) -> Json:
    """What a Trace keeps of a picture or video sent as base64: never its bytes."""
    data = base64.b64decode(encoded)
    return {
        "media_type": media_type,
        "bytes": len(data),
        "fingerprint": hashlib.sha256(data).hexdigest(),
    }
