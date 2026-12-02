"""The cloud computer's key: the service keeps only its SHA-256 and compares in constant time."""

import hashlib
import hmac

_BEARER = "Bearer "


def hash_of(key: str) -> str:
    """The SHA-256 the service is started with, in hex."""
    return hashlib.sha256(key.encode()).hexdigest()


def matches(authorization: str | None, key_hash: str) -> bool:
    """Whether an `Authorization: Bearer <key>` header carries the key whose hash is `key_hash`."""
    if not authorization or not authorization.startswith(_BEARER):
        return False
    return hmac.compare_digest(hash_of(authorization.removeprefix(_BEARER)), key_hash)
