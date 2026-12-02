"""Signed expiring pagination cursors bound to a Profile, source, connection and query."""

import base64
import hashlib
import hmac
import json
from typing import Any

from atlas import paths
from atlas.local_secrets import secret


def _key() -> bytes:
    key = secret(paths.research_cursor_key())
    if len(key) != 32:
        raise ValueError(
            "The research cursor signing key is invalid, so Atlas can't page past the first"
            " results. Tell the user that's on Atlas's side."
        )
    return key


def pack(scope: str, continuation: str, now: float) -> str:
    payload = json.dumps([scope, continuation, now + 86400], separators=(",", ":")).encode()
    signature = hmac.digest(_key(), payload, "sha256")
    return base64.urlsafe_b64encode(signature + payload).decode()


def unpack(scope: str, cursor: str, now: float) -> str:
    """Reject a changed/expired cursor before any provider dispatch."""
    try:
        if len(cursor) > 4096:
            raise ValueError()
        raw = base64.b64decode(cursor, altchars=b"-_", validate=True)
        signature, payload = raw[:32], raw[32:]
        if not hmac.compare_digest(signature, hmac.digest(_key(), payload, "sha256")):
            raise ValueError()
        data: Any = json.loads(payload)
        if len(data) != 3 or data[0] != scope or data[2] <= now or not isinstance(data[1], str):
            raise ValueError()
        return data[1]
    except (ValueError, TypeError, IndexError):
        raise ValueError(
            "The research cursor is invalid, expired or belongs to another query."
        ) from None


def scope(source: str, connection: str, arguments: dict[str, Any]) -> str:
    digest = hashlib.sha256(json.dumps(arguments, sort_keys=True).encode()).hexdigest()
    return source + ":" + connection + ":" + digest
