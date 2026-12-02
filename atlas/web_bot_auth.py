"""Atlas's Web Bot Auth key, the one the cloud browser signs its requests with (RFC 9421 HTTP
message signatures, as Cloudflare's signed agents read them), and its key directory: the public
key, served at `DIRECTORY_PATH` on the server's public address and signed with the key itself,
so a site, and Cloudflare at registration, knows the server holds it.

The key is a server secret (`KEY`, set with `set-key`), the 32-byte Ed25519 private key in
base64url. The gateway serves the directory; the machine broker hands the key to each cloud
computer as it boots, while signing is switched on in the machine settings
(docs/adr/2026-10-29-the-cloud-browser-signs-its-requests-with-atlass-key.md).
"""

import base64
import binascii
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

KEY = "WEB_BOT_AUTH_KEY"
DIRECTORY_PATH = "/.well-known/http-message-signatures-directory"
MEDIA_TYPE = "application/http-message-signatures-directory+json"
_TAG = "http-message-signatures-directory"
# How long a directory's signature holds; Cloudflare's own example directory signs for 5 minutes.
_SIGNATURE_SECONDS = 300


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def signing_key(environment: Mapping[str, str]) -> str | None:
    """The key `environment` holds; None when it holds none, or one that isn't a key."""
    text = environment.get(KEY, "")
    try:
        if len(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))) == 32:
            return text
    except (binascii.Error, ValueError):
        pass
    return None


def directory(key: str, authority: str, now: int) -> tuple[bytes, dict[str, str]]:
    """The directory of `key` as served at `authority` (`host[:port]`) at `now`: its body and the
    headers that type and sign it."""
    private = Ed25519PrivateKey.from_private_bytes(
        base64.urlsafe_b64decode(key + "=" * (-len(key) % 4))
    )
    x = _b64url(private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
    # RFC 8037 Appendix A.3: an Ed25519 key's JWK thumbprint, its keyid.
    canonical = json.dumps({"crv": "Ed25519", "kty": "OKP", "x": x}, separators=(",", ":"))
    keyid = _b64url(hashlib.sha256(canonical.encode()).digest())
    body = json.dumps({"keys": [{"kty": "OKP", "crv": "Ed25519", "kid": keyid, "x": x}]})
    # Cloudflare's directory validator reads `@authority` with `req` and no other component.
    parameters = (
        f'("@authority";req);created={now};keyid="{keyid}";alg="ed25519"'
        f';expires={now + _SIGNATURE_SECONDS};tag="{_TAG}"'
    )
    base = f'"@authority";req: {authority.lower()}\n"@signature-params": {parameters}'
    signature = base64.b64encode(private.sign(base.encode())).decode()
    return body.encode(), {
        "Content-Type": MEDIA_TYPE,
        "Cache-Control": f"public, max-age={_SIGNATURE_SECONDS // 5}",
        "Signature-Input": f"binding0={parameters}",
        "Signature": f"binding0=:{signature}:",
    }


def for_machines(
    switched_on: bool, environment: Mapping[str, str], server_url: Path
) -> dict[str, str] | None:
    """What each booting cloud computer is given to sign with: the key and the https address of
    the server whose gateway serves its directory (`server_url`'s); None, so machines sign
    nothing, unless signing is `switched_on` and the server has both."""
    key = signing_key(environment)
    try:
        agent = server_url.read_text().strip()
    except OSError:
        return None
    if not switched_on or key is None or not agent.startswith("https://"):
        return None
    return {"key": key, "agent": agent}
