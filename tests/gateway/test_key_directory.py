"""The gateway publishes Atlas's Web Bot Auth key directory at the well-known address sites (and
Cloudflare's signed-agents programme) look for, signed with that key so a reader knows the
server holds it. The key and keyid are RFC 9421's Ed25519 test key, as Cloudflare's reference
test vectors give them (github.com/cloudflare/web-bot-auth, Apache-2.0)."""

import base64
import time
from dataclasses import dataclass

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from http_message_signatures import algorithms
from http_message_signatures.resolvers import MappingKeyResolver
from http_message_signatures.signatures import HTTPMessageVerifier

from tests.gateway.servers import Server

PATH = "/.well-known/http-message-signatures-directory"
CADDY = {"x-forwarded-host": "atlas.esoteria.ai", "x-forwarded-proto": "https"}
RFC_9421_SEED = "n4Ni-HpISpVObnQMW0wOhCKROaIKqKtW_2ZYb2p9KcU"
RFC_9421_PUBLIC = "JrQLj5P_89iXES9-vFgrIy29clF9CC_oPPsw3c5D0bs"
RFC_9421_KEYID = "poqkLGiymh_W0uP6PZFw-dvez3QJT5SolqXBCW38r0U"


@dataclass
class _Request:
    method: str
    url: str
    headers: dict[str, str]


@dataclass
class _Response:
    status_code: int
    headers: dict[str, str]
    request: _Request


def test_the_gateway_serves_the_key_directory_signed_with_its_key(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WEB_BOT_AUTH_KEY", RFC_9421_SEED)
    server.wall[0] = time.time()  # the verifier below checks the signature's times against now

    response = server.gateway().get(PATH, headers=CADDY)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/http-message-signatures-directory+json"
    assert response.json() == {
        "keys": [{"kty": "OKP", "crv": "Ed25519", "kid": RFC_9421_KEYID, "x": RFC_9421_PUBLIC}]
    }
    public = Ed25519PublicKey.from_public_bytes(base64.urlsafe_b64decode(RFC_9421_PUBLIC + "="))
    verifier = HTTPMessageVerifier(
        signature_algorithm=algorithms.ED25519,  # pyright: ignore[reportPrivateImportUsage] - cryptography exports the name only through this module
        key_resolver=MappingKeyResolver(public_keys={RFC_9421_KEYID: public}, private_keys={}),
    )
    asked = _Request("GET", f"https://atlas.esoteria.ai{PATH}", {})
    answered = _Response(200, dict(response.headers), asked)
    verified = verifier.verify(  # pyright: ignore[reportUnknownMemberType] - http_message_signatures leaves verify untyped
        answered,
        expect_tag="http-message-signatures-directory",
        require_components=('"@authority";req',),
    )
    assert [result.parameters["keyid"] for result in verified] == [RFC_9421_KEYID]


def test_no_directory_without_a_key_or_a_host(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("WEB_BOT_AUTH_KEY", raising=False)
    assert server.gateway().get(PATH, headers=CADDY).status_code == 404

    monkeypatch.setenv("WEB_BOT_AUTH_KEY", RFC_9421_SEED)
    # Caddy names the host on every request; without it there is no authority to sign.
    assert server.gateway().get(PATH).status_code == 404
