"""Google-signed Pub/Sub tokens require the exact configured audience and service account. A token
Atlas couldn't check, because it couldn't download Google's signing certificates, is neither
valid nor invalid: it is `Unchecked`, and its notice is left for Pub/Sub to deliver again."""

import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx
from google.auth import jwt
from pydantic import TypeAdapter

logger = logging.getLogger(__name__)

CERTIFICATES = "https://www.googleapis.com/oauth2/v1/certs"
# Google's clock may run a few seconds ahead of the server's; without leeway a fresh token is
# "not yet valid" and the push is refused.
CLOCK_SKEW_SECONDS = 30
FRESH_SECONDS = 300
# Google rotates its signing keys about daily, so certificates a day old rarely hold the key a new
# token names; keeping them longer would only trust a withdrawn key for longer.
STALE_SECONDS = 86400
# After a failed download the next waits a minute, so the notices meanwhile are checked at once
# with the kept certificates instead of each waiting out a timeout.
RETRY_SECONDS = 60
# Pub/Sub waits about 10 seconds for a push's answer; the download must leave time to give one.
TIMEOUT_SECONDS = 5
_MAX_AGE = re.compile(r"(?:^|,)\s*max-age\s*=\s*(\d+)", re.IGNORECASE)


def _fresh_for(cache_control: str) -> float:
    match = _MAX_AGE.search(cache_control)
    if not match:
        return FRESH_SECONDS
    return float(max(FRESH_SECONDS, min(int(match.group(1)), STALE_SECONDS)))


@dataclass(frozen=True)
class Valid:
    pass


@dataclass(frozen=True)
class Invalid:
    pass


@dataclass(frozen=True)
class Unchecked:
    cause: str


Verdict = Valid | Invalid | Unchecked
_CERTIFICATES = TypeAdapter(dict[str, str])


class Certificates:
    """Google's signing certificates, cached by Cache-Control and revalidated with ETag."""

    def __init__(self, http: httpx.AsyncClient | None) -> None:
        self._http = http
        self._kept: tuple[float, dict[str, str]] | None = None
        self._etag: str | None = None
        self._fresh_until = 0.0
        self._retry_at = 0.0
        self._failure = ""

    async def check(
        self, token: str, audience: str, service_account: str, *, now: float
    ) -> Verdict:
        if len(token) > 16000 or token.count(".") != 2:
            return Invalid()
        decoder: Any = jwt
        try:
            key_id = decoder.decode_header(token).get("kid")
        except ValueError:
            return Invalid()
        certificates = await self._current(now)
        if isinstance(certificates, Unchecked):
            return certificates
        held, fresh = certificates
        if not fresh and key_id not in held:
            return Unchecked(f"the kept certificates lack its key; {self._failure}")
        try:
            claims: dict[str, Any] = decoder.decode(
                token, certs=held, audience=audience, clock_skew_in_seconds=CLOCK_SKEW_SECONDS
            )
        except ValueError:
            return Invalid()
        genuine = (
            claims.get("iss") in {"accounts.google.com", "https://accounts.google.com"}
            and claims.get("email") == service_account
            and claims.get("email_verified") is True
        )
        return Valid() if genuine else Invalid()

    async def _current(self, now: float) -> tuple[dict[str, str], bool] | Unchecked:
        kept = self._kept
        if kept is not None and now < self._fresh_until:
            return kept[1], True
        if now >= self._retry_at:
            try:
                downloaded, etag, ttl = await self._download(
                    etag=self._etag if kept is not None else None
                )
            except (httpx.HTTPError, ValueError) as error:
                self._retry_at = now + RETRY_SECONDS
                self._failure = (
                    f"couldn't download Google's signing certificates ({type(error).__name__}:"
                    f" {error})"
                )
                age = "none kept" if kept is None else f"kept from {round(now - kept[0])} s ago"
                logger.warning("%s; %s", self._failure, age)
            else:
                certs = kept[1] if downloaded is None and kept is not None else downloaded
                if certs is not None:
                    self._kept = (now, certs)
                    if etag is not None:
                        self._etag = etag
                    self._fresh_until = now + ttl
                    return certs, True
        if kept is not None and now - kept[0] < STALE_SECONDS:
            return kept[1], False
        return Unchecked(self._failure)

    async def _download(
        self, *, etag: str | None = None
    ) -> tuple[dict[str, str] | None, str | None, float]:
        headers = {"If-None-Match": etag} if etag else {}
        if self._http is None:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
                response = await client.get(CERTIFICATES, headers=headers)
        else:
            response = await self._http.get(CERTIFICATES, headers=headers, timeout=TIMEOUT_SECONDS)
        if response.status_code == 304 and etag is not None:
            return (
                None,
                response.headers.get("etag") or etag,
                _fresh_for(response.headers.get("cache-control", "")),
            )
        response.raise_for_status()
        return (
            _CERTIFICATES.validate_json(response.content),
            response.headers.get("etag"),
            _fresh_for(response.headers.get("cache-control", "")),
        )
