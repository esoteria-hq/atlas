"""Web Bot Auth: Chrome's requests signed with Atlas's key (RFC 9421 HTTP message signatures, as
draft-meunier-webbotauth-httpsig-protocol and Cloudflare's signed agents read them), so sites that
trust signed agents can tell Atlas's browser from an anonymous bot.

The key and the address of Atlas's key directory come from a file the machine takes from the
server as it boots (`infra/cloud-computer/take-release.sh`); no file, no signing. Signing happens
inside Chrome, over its remote-control socket, before the browsing proxy sees the request. Only
requests to public sites are signed: never one to the machine itself, a private or link-local
address, or a name that is only the network's own
(docs/adr/2026-10-29-the-cloud-browser-signs-its-requests-with-atlass-key.md).
"""

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import os
import time
from ipaddress import ip_address
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import websockets
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from cloud_computer.public_address import is_public

logger = logging.getLogger(__name__)

_LABEL = "sig1"
_TAG = "web-bot-auth"
# Cloudflare: keep expiry short, a minute is often enough; it checks no nonce, so expiry is the
# replay guard.
_LIFETIME = 60
_NONCE_BYTES = 64
_DEFAULT_PORTS = {"http": "80", "https": "443"}
# The headers the signature owns; a page's own are replaced, never sent beside them.
_OWNED = frozenset({"signature", "signature-input", "signature-agent"})
# Page loads and the page's API calls are signed: where sites decide whether to challenge a bot.
# Images, scripts, styles, fonts and media aren't: each signed request waits on a round trip to
# the service, and a page loads hundreds of those.
_SIGNED_KINDS = ("Document", "XHR", "Fetch")
_START_SECONDS = 10.0


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Signer:
    """Signs requests with the Ed25519 key whose 32-byte private `seed` is given, naming `agent`
    (the https origin that serves Atlas's key directory) in each request's Signature-Agent."""

    def __init__(self, seed: bytes, agent: str, *, lifetime: int = _LIFETIME) -> None:
        if (
            not agent.startswith("https://")
            or any(c in agent for c in '"\\ ')
            or not agent.isascii()
        ):
            raise ValueError("The key directory's address must be a plain https address.")
        self._key = Ed25519PrivateKey.from_private_bytes(seed)
        self._agent = agent
        self._lifetime = lifetime
        public = self._key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        # RFC 8037 Appendix A.3: the JWK thumbprint of an Ed25519 key, its keyid.
        jwk = json.dumps(
            {"crv": "Ed25519", "kty": "OKP", "x": _b64url(public)}, separators=(",", ":")
        )
        self.keyid = _b64url(hashlib.sha256(jwk.encode()).digest())

    @classmethod
    def from_file(cls, path: Path) -> "Signer | None":
        """The signer `path` describes (`{"key": <the seed, base64url>, "agent": <https origin>}`);
        None when there is no such file or it can't be read as one, so Chrome signs nothing."""
        try:
            saved: Any = json.loads(path.read_text())
            key = str(saved["key"])
            return cls(base64.urlsafe_b64decode(key + "=" * (-len(key) % 4)), str(saved["agent"]))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            logger.warning("Web Bot Auth is off: %s isn't a signing key file", path)
            return None

    def headers(
        self, url: str, *, now: float | None = None, nonce: bytes | None = None
    ) -> dict[str, str]:
        """The Signature-Agent, Signature-Input and Signature headers for a request to `url`,
        created `now` (the clock's, unless given) with a fresh random `nonce` unless given."""
        parts = urlsplit(url)
        authority = parts.netloc.rpartition("@")[2].lower()
        host, colon, port = authority.rpartition(":")
        if colon and port == _DEFAULT_PORTS.get(parts.scheme):
            authority = host
        created = int(time.time() if now is None else now)
        nonce_text = base64.b64encode(os.urandom(_NONCE_BYTES) if nonce is None else nonce).decode()
        agent = f'"{self._agent}"'
        parameters = (
            '("@authority" "signature-agent")'
            f';created={created};keyid="{self.keyid}";alg="ed25519"'
            f';expires={created + self._lifetime};nonce="{nonce_text}";tag="{_TAG}"'
        )
        base = (
            f'"@authority": {authority}\n'
            f'"signature-agent": {agent}\n'
            f'"@signature-params": {parameters}'
        )
        signature = base64.b64encode(self._key.sign(base.encode())).decode()
        return {
            "Signature-Agent": agent,
            "Signature-Input": f"{_LABEL}={parameters}",
            "Signature": f"{_LABEL}=:{signature}:",
        }


class RequestSigning:
    """Signs the requests of the Chrome at `browser_socket` while it runs: Chrome pauses each
    page load and API call and this adds the signature before Chrome sends it.

    It holds its own remote-control connection, browser-wide, so every tab, frame and worker is
    covered. Should that connection drop, Chrome sends requests on unsigned rather than holding
    them; a request this can't sign goes on unsigned too. Browsing never waits on signing.
    """

    def __init__(self, signer: Signer, browser_socket: str) -> None:
        self._signer = signer
        self._socket_address = browser_socket
        self._reading: asyncio.Task[None] | None = None

    @classmethod
    async def started(cls, signer: Signer, browser_socket: str) -> "RequestSigning | None":
        """Signing, once Chrome pauses requests for it; None, and Chrome browses unsigned, when
        Chrome won't."""
        signing = cls(signer, browser_socket)
        try:
            async with asyncio.timeout(_START_SECONDS):
                await signing._start()
        except (OSError, websockets.WebSocketException, TimeoutError, ValueError):
            logger.warning("Web Bot Auth is off for this Chrome: it didn't take the signing hook")
            return None
        return signing

    async def _start(self) -> None:
        socket = await websockets.connect(self._socket_address, max_size=None)
        patterns = [
            {"urlPattern": "*", "resourceType": kind, "requestStage": "Request"}
            for kind in _SIGNED_KINDS
        ]
        enable = {"id": 1, "method": "Fetch.enable", "params": {"patterns": patterns}}
        try:
            await socket.send(json.dumps(enable))
            while (answer := json.loads(await socket.recv())).get("id") != 1:
                pass
            if "error" in answer:
                raise ValueError(str(answer["error"]))
        except BaseException:
            await socket.close()
            raise
        self._reading = asyncio.create_task(self._sign_each(socket))

    async def close(self) -> None:
        reading, self._reading = self._reading, None
        if reading is not None:
            reading.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await reading

    async def _sign_each(self, socket: websockets.ClientConnection) -> None:
        number = 1
        try:
            async for message in socket:
                event = json.loads(message)
                if event.get("method") != "Fetch.requestPaused":
                    continue
                number += 1
                paused = event["params"]
                answer: dict[str, Any] = {"requestId": paused["requestId"]}
                with contextlib.suppress(ValueError, KeyError, TypeError):
                    answer["headers"] = self._signed(paused["request"])
                await socket.send(
                    json.dumps({"id": number, "method": "Fetch.continueRequest", "params": answer})
                )
        except websockets.WebSocketException:
            logger.warning("Web Bot Auth stopped: Chrome's remote-control connection closed")
        finally:
            await socket.close()

    def _signed(self, request: dict[str, Any]) -> list[dict[str, str]]:
        url = str(request["url"])
        parts = urlsplit(url)
        if parts.scheme not in _DEFAULT_PORTS or not _public_host(parts.hostname or ""):
            raise ValueError("Only web requests to public sites are signed.")
        kept = [
            {"name": name, "value": str(value)}
            for name, value in dict(request.get("headers", {})).items()
            if name.lower() not in _OWNED
        ]
        signed = self._signer.headers(url)
        return kept + [{"name": name, "value": value} for name, value in signed.items()]


# Names a network keeps for itself: the machine's own, mDNS's and EC2's internal ones.
_LOCAL_NAMES = (".localhost", ".local", ".internal")


def _public_host(host: str) -> bool:
    """A public address, or a dotted name that isn't one a network keeps for itself. A name isn't
    looked up: one that resolves privately goes through the proxy, which refuses it."""
    host = host.rstrip(".").lower()
    try:
        return is_public(ip_address(host))
    except ValueError:
        return "." in host and not f".{host}".endswith(_LOCAL_NAMES)
