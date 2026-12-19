"""The Traces' texts (`trace_texts`): each stored once, by the fingerprint of its words, scrubbed
of secrets first."""

import base64
import hashlib
import json
import os
import re
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, cast

from atlas.credential_values import SHORTEST_MASKED, generation, remember
from atlas.text_security import redact

type Json = dict[str, Any]

REF = "$text"
_SECRET_NAMES = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD)$")
_DATA_URL = re.compile(r"^data:([^;,]+);base64,(.*)$", re.DOTALL)
_encode_json = json.JSONEncoder(ensure_ascii=False).encode
# Well under SQLite's bind-parameter limit (500 single-column or 250 two-column rows).
_SELECT_AT_ONCE = 500
_INSERT_AT_ONCE = 250

_env_cache_lock = threading.Lock()
_env_snapshot: dict[Any, Any] | None = None
_env_secrets: tuple[str, ...] = ()
_env_remembered_gen = -1


def _env_secrets_tuple(*, remember_all: bool) -> tuple[str, ...]:
    global _env_snapshot, _env_secrets, _env_remembered_gen
    raw: object = getattr(os.environ, "_data", None)
    if isinstance(raw, dict):
        raw_dict = cast(dict[Any, Any], raw)
        with _env_cache_lock:
            if _env_snapshot is None or _env_snapshot != raw_dict:
                _env_snapshot = raw_dict.copy()
                _env_secrets = tuple(
                    value
                    for name, value in os.environ.items()
                    if len(value) >= 8 and _SECRET_NAMES.search(name)
                )
                _env_remembered_gen = -1
            found = _env_secrets
            if remember_all and _env_remembered_gen != generation():
                for secret in found:
                    remember(secret)
                _env_remembered_gen = generation()
            return found
    found = tuple(
        value
        for name, value in os.environ.items()
        if len(value) >= 8 and _SECRET_NAMES.search(name)
    )
    if remember_all:
        for secret in found:
            remember(secret)
    return found


def secrets() -> list[str]:
    return list(_env_secrets_tuple(remember_all=False))


def scrubbed(text: str, known: Sequence[str] | None = None) -> str:
    """`text` with every secret in it (`known`, by default the key file's) as [REDACTED]."""
    if known is None:
        _env_secrets_tuple(remember_all=True)
        return redact(text)
    return _scrubbed(text, known, remember_known=True)


def _scrubbed(text: str, known: Sequence[str], *, remember_known: bool) -> str:
    for secret in known:
        if remember_known:
            remember(secret)
        # Values of length >= SHORTEST_MASKED are scrubbed by `redact` via `credential_values`.
        if len(secret) < SHORTEST_MASKED:
            text = text.replace(secret, "[REDACTED]")
    return redact(text)


def text_of(database: sqlite3.Connection, fingerprint: str) -> str:
    (text,) = database.execute(
        "SELECT text FROM trace_texts WHERE fingerprint = ?", (fingerprint,)
    ).fetchone()
    return str(text)


class _Sent(NamedTuple):
    credentials_generation: int
    scrub: bool
    sha256: str


class Entry(NamedTuple):
    text: str
    scrub: bool = True
    prepare: Callable[[], str] | None = None


def text_entry(text: str, *, scrub: bool = True, prepare: Callable[[], str] | None = None) -> Entry:
    return Entry(text, scrub, prepare)


def _item_entry(item: Json) -> Entry:
    """One input item: a reasoning item exactly (its encrypted content goes back to the model
    as it came), any other scrubbed, its pictures and videos as their fingerprints."""
    written = _encode_json(item)
    if item.get("type") == "reasoning":
        return Entry(written, scrub=False, prepare=None)

    def _prepare() -> str:
        return json.dumps(_without_pictures(item))

    return Entry(written, scrub=True, prepare=_prepare)


class Keeper:
    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        self.named: set[str] = set()
        self._secrets = list(_env_secrets_tuple(remember_all=True))

    @property
    def secrets(self) -> list[str]:
        return self._secrets

    def item(self, item: Json) -> Json:
        """One input item: a reasoning item exactly (its encrypted content goes back to the model
        as it came), any other scrubbed, its pictures and videos as their fingerprints."""
        return self.keep_all([_item_entry(item)])[0]

    def text(
        self, text: str, *, scrub: bool = True, prepare: Callable[[], str] | None = None
    ) -> Json:
        return self.keep_all([Entry(text, scrub, prepare)])[0]

    def scrub_texts(self, texts: Sequence[str]) -> list[str]:
        """Each text in `texts` scrubbed of secrets, cached by content and credential generation."""
        if not texts:
            return []
        gen = generation()
        sents = [
            _Sent(gen, scrub=True, sha256=hashlib.sha256(text.encode()).hexdigest())
            for text in texts
        ]
        cached = _get_stored_many(sents)
        out: list[str] = []
        to_store: list[tuple[_Sent, str]] = []
        for text, sent, hit in zip(texts, sents, cached, strict=True):
            if hit is not None:
                out.append(hit)
                continue
            cleaned = _scrubbed(text, self._secrets, remember_known=False)
            to_store.append((sent, cleaned))
            out.append(cleaned)
        if to_store:
            _keep_scrubbed_many(to_store)
        return out

    def keep_all(self, entries: Sequence[Entry]) -> list[Json]:
        """Store every entry in `entries`, batching the DB existence check and inserts."""
        if not entries:
            return []
        gen = generation()
        sents = [
            _Sent(gen, entry.scrub, hashlib.sha256(entry.text.encode()).hexdigest())
            for entry in entries
        ]
        known_list = _get_seen_many(sents)
        present = _present_fingerprints(self._database, known_list)
        results: list[Json] = []
        to_insert: dict[str, str] = {}
        new_seen: list[tuple[_Sent, str]] = []
        for entry, sent, known in zip(entries, sents, known_list, strict=True):
            if known is not None and known in present:
                self.named.add(known)
                results.append({REF: known})
                continue
            fingerprint, stored = self._resolve(entry, sent)
            if fingerprint not in present and fingerprint not in to_insert:
                to_insert[fingerprint] = stored
            new_seen.append((sent, fingerprint))
            self.named.add(fingerprint)
            results.append({REF: fingerprint})
        if to_insert:
            _insert_texts(self._database, list(to_insert.items()))
        if new_seen:
            _put_seen_many(new_seen)
        return results

    def _resolve(self, entry: Entry, sent: _Sent) -> tuple[str, str]:
        stored = _get_stored(sent)
        if stored is None:
            stored = entry.prepare() if entry.prepare else entry.text
            if entry.scrub:
                stored = _scrubbed(stored, self._secrets, remember_known=False)
            _keep_scrubbed(sent, stored)
        return hashlib.sha256(stored.encode()).hexdigest(), stored


def _present_fingerprints(
    database: sqlite3.Connection, known_list: Sequence[str | None]
) -> set[str]:
    candidates = list(dict.fromkeys(fp for fp in known_list if fp is not None))
    present: set[str] = set()
    for start in range(0, len(candidates), _SELECT_AT_ONCE):
        chunk = candidates[start : start + _SELECT_AT_ONCE]
        marks = ",".join("?" * len(chunk))
        present.update(
            fp
            for (fp,) in database.execute(
                f"SELECT fingerprint FROM trace_texts WHERE fingerprint IN ({marks})",
                chunk,
            )
        )
    return present


def _insert_texts(database: sqlite3.Connection, rows: Sequence[tuple[str, str]]) -> None:
    for start in range(0, len(rows), _INSERT_AT_ONCE):
        chunk = rows[start : start + _INSERT_AT_ONCE]
        marks = ",".join("(?, ?)" for _ in chunk)
        params: list[str] = []
        for fp, text_val in chunk:
            params.extend((fp, text_val))
        database.execute(
            f"INSERT OR IGNORE INTO trace_texts (fingerprint, text) VALUES {marks}",
            params,
        )


def link_call_texts(database: sqlite3.Connection, call_id: str, named: set[str]) -> None:
    """Link `call_id` to every fingerprint in `named` in batched multi-row inserts."""
    _link_rows(
        database,
        "INSERT OR IGNORE INTO trace_call_texts (call_id, fingerprint) VALUES ",
        call_id,
        named,
    )


def link_run_texts(database: sqlite3.Connection, run_id: str, named: set[str]) -> None:
    """Link `run_id` to every fingerprint in `named` in batched multi-row inserts."""
    _link_rows(
        database,
        "INSERT OR IGNORE INTO run_texts (run_id, fingerprint) VALUES ",
        run_id,
        named,
    )


def _link_rows(
    database: sqlite3.Connection, statement_prefix: str, owner_id: str, named: set[str]
) -> None:
    if not named:
        return
    fingerprints = list(named)
    for start in range(0, len(fingerprints), _INSERT_AT_ONCE):
        chunk = fingerprints[start : start + _INSERT_AT_ONCE]
        marks = ",".join("(?, ?)" for _ in chunk)
        params: list[str] = []
        for fingerprint in chunk:
            params.extend((owner_id, fingerprint))
        database.execute(statement_prefix + marks, params)


def keep_body(database: sqlite3.Connection, body: Json) -> tuple[Json, set[str]]:
    """Store `body`'s instructions, message/input items, and tool schemas in one batched pass."""
    keep = Keeper(database)
    kept = dict(body)
    entries: list[Entry] = []
    instructions_at: int | None = None
    if isinstance(body.get("instructions"), str):
        instructions_at = len(entries)
        entries.append(text_entry(body["instructions"]))
    list_ranges: list[tuple[str, int, int]] = []
    for key in ("input", "messages", "contents"):
        if isinstance(body.get(key), list):
            start = len(entries)
            entries.extend(_item_entry(item) for item in body[key])
            list_ranges.append((key, start, len(entries)))
    tools_at: int | None = None
    if body.get("tools"):
        tools_at = len(entries)
        tools_val = body["tools"]
        entries.append(
            text_entry(
                _encode_json(tools_val),
                scrub=False,
                prepare=lambda tools_val=tools_val: _encode_json(
                    _scrubbed_schema(tools_val, keep.secrets)
                ),
            )
        )
    refs = keep.keep_all(entries)
    if instructions_at is not None:
        kept["instructions"] = refs[instructions_at]
    for key, start, end in list_ranges:
        kept[key] = refs[start:end]
    if tools_at is not None:
        kept["tools"] = refs[tools_at]
    return kept, keep.named


def _scrubbed_schema(value: Any, known: list[str]) -> Any:
    if isinstance(value, str):
        return _scrubbed(value, known, remember_known=False)
    if isinstance(value, dict):
        return {key: _scrubbed_schema(part, known) for key, part in cast(Json, value).items()}
    if isinstance(value, list):
        return [_scrubbed_schema(part, known) for part in cast(list[Any], value)]
    return value


_cache_lock = threading.Lock()
_SEEN: OrderedDict[_Sent, str] = OrderedDict()
_SEEN_AT_MOST = 50_000
# Each text sent as it was stored, scrubbed, so the next profile sending it again (the same prompt
# and tools) skips the scrub.
_STORED_TEXT: OrderedDict[_Sent, str] = OrderedDict()
_STORED_TEXT_AT_MOST = 8_000_000
_stored_text_size = 0


def _get_seen_many(sents: Sequence[_Sent]) -> list[str | None]:
    with _cache_lock:
        found: list[str | None] = []
        for sent in sents:
            fp = _SEEN.get(sent)
            if fp is not None:
                _SEEN.move_to_end(sent)
            found.append(fp)
        return found


def _put_seen_many(items: Sequence[tuple[_Sent, str]]) -> None:
    with _cache_lock:
        for sent, fingerprint in items:
            _SEEN[sent] = fingerprint
            _SEEN.move_to_end(sent)
        while len(_SEEN) > _SEEN_AT_MOST:
            _SEEN.popitem(last=False)


def _get_stored(sent: _Sent) -> str | None:
    with _cache_lock:
        stored = _STORED_TEXT.get(sent)
        if stored is not None:
            _STORED_TEXT.move_to_end(sent)
        return stored


def _get_stored_many(sents: Sequence[_Sent]) -> list[str | None]:
    with _cache_lock:
        found: list[str | None] = []
        for sent in sents:
            stored = _STORED_TEXT.get(sent)
            if stored is not None:
                _STORED_TEXT.move_to_end(sent)
            found.append(stored)
        return found


def _keep_scrubbed(sent: _Sent, stored: str) -> None:
    _keep_scrubbed_many([(sent, stored)])


def _keep_scrubbed_many(items: Sequence[tuple[_Sent, str]]) -> None:
    global _stored_text_size
    with _cache_lock:
        for sent, stored in items:
            if len(stored) > _STORED_TEXT_AT_MOST:
                continue
            previous = _STORED_TEXT.get(sent)
            if previous is not None:
                _stored_text_size -= len(previous)
            _STORED_TEXT[sent] = stored
            _STORED_TEXT.move_to_end(sent)
            _stored_text_size += len(stored)
        while _stored_text_size > _STORED_TEXT_AT_MOST and _STORED_TEXT:
            _, evicted = _STORED_TEXT.popitem(last=False)
            _stored_text_size -= len(evicted)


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
