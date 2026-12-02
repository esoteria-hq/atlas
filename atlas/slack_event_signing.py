"""Slack's v0 raw-body signature and five-minute replay fence for signed HTTP callbacks."""

import hashlib
import hmac
import re


def valid(raw: bytes, stamp: str, signature: str, secret: str, now: float) -> bool:
    if not secret or not re.fullmatch(r"[0-9]{1,15}", stamp):
        return False
    if abs(now - int(stamp)) > 300 or not re.fullmatch(r"v0=[0-9a-f]{64}", signature):
        return False
    digest = hmac.new(secret.encode(), b"v0:" + stamp.encode() + b":" + raw, hashlib.sha256)
    return hmac.compare_digest(signature, "v0=" + digest.hexdigest())
