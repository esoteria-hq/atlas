"""RFC-6238 TOTP (2FA) secret normalization and code generation for Vault logins.

Pure stdlib leaf: accepts either a raw Base32 secret or an `otpauth://totp/...` URI and computes
the current time-based one-time password for a caller-supplied timestamp.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import struct
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

_ALGORITHMS = {
    "SHA1": hashlib.sha1,
    "SHA256": hashlib.sha256,
    "SHA512": hashlib.sha512,
}
_MIN_SECRET_BYTES = 10
_MAX_SECRET_BYTES = 128


@dataclass(frozen=True, slots=True)
class TotpConfig:
    secret_bytes: bytes
    digits: int = 6
    period: int = 30
    algorithm: str = "SHA1"


def parse_totp(raw: str) -> TotpConfig:
    """Parse and validate a raw Base32 secret or `otpauth://totp/...` URI."""
    text = raw.strip()
    if not text:
        raise ValueError("Authenticator key is empty.")
    digits = 6
    period = 30
    algorithm = "SHA1"
    secret_text = text
    if text.lower().startswith("otpauth://"):
        parsed = urlparse(text)
        if parsed.scheme.lower() != "otpauth" or parsed.netloc.lower() != "totp":
            raise ValueError("Only otpauth://totp/ authenticator URIs are supported.")
        query = parse_qs(parsed.query)
        secret_text = (query.get("secret") or [""])[0].strip()
        if not secret_text:
            raise ValueError("Authenticator URI is missing its secret parameter.")
        if raw_digits := (query.get("digits") or [""])[0].strip():
            try:
                digits = int(raw_digits)
            except ValueError as error:
                raise ValueError("Authenticator digits must be 6 or 8.") from error
            if digits not in (6, 8):
                raise ValueError("Authenticator digits must be 6 or 8.")
        if raw_period := (query.get("period") or [""])[0].strip():
            try:
                period = int(raw_period)
            except ValueError as error:
                raise ValueError("Authenticator period must be between 15 and 120 seconds.") from (
                    error
                )
            if not (15 <= period <= 120):
                raise ValueError("Authenticator period must be between 15 and 120 seconds.")
        if raw_alg := (query.get("algorithm") or [""])[0].strip().upper():
            if raw_alg not in _ALGORITHMS:
                raise ValueError("Authenticator algorithm must be SHA1, SHA256, or SHA512.")
            algorithm = raw_alg

    cleaned = "".join(ch for ch in secret_text.upper() if ch not in " -")
    if not cleaned:
        raise ValueError("Authenticator key is empty.")
    padded = cleaned + "=" * ((8 - len(cleaned) % 8) % 8)
    try:
        secret_bytes = base64.b32decode(padded, casefold=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("Authenticator key must be a valid Base32 secret or otpauth URI.") from (
            error
        )
    if not (_MIN_SECRET_BYTES <= len(secret_bytes) <= _MAX_SECRET_BYTES):
        raise ValueError("Authenticator key must decode to between 10 and 128 bytes.")
    return TotpConfig(secret_bytes=secret_bytes, digits=digits, period=period, algorithm=algorithm)


def normalize_totp_secret(raw: str) -> str:
    """Validate and return a canonical string representation of a TOTP secret or URI."""
    config = parse_totp(raw)
    encoded = base64.b32encode(config.secret_bytes).decode("ascii").rstrip("=")
    if config.digits == 6 and config.period == 30 and config.algorithm == "SHA1":
        return encoded
    return (
        f"otpauth://totp/Atlas?secret={encoded}&digits={config.digits}"
        f"&period={config.period}&algorithm={config.algorithm}"
    )


def totp_code(secret_or_uri: str, *, now: float) -> tuple[str, int, int]:
    """Return `(code, seconds_remaining, period)` for `secret_or_uri` at Unix timestamp `now`."""
    config = parse_totp(secret_or_uri)
    step = int(now // config.period)
    counter = struct.pack(">Q", max(0, step))
    digest = hmac.new(config.secret_bytes, counter, _ALGORITHMS[config.algorithm]).digest()
    offset = digest[-1] & 0x0F
    truncated = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    code = str(truncated % (10**config.digits)).zfill(config.digits)
    elapsed = int(now) % config.period
    remaining = config.period - elapsed
    return code, remaining, config.period
