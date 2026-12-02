"""Chrome's own requests carry a Web Bot Auth signature (RFC 9421 HTTP message signatures, as
Cloudflare's signed-agents programme reads them) when the machine has Atlas's signing key, and
none when it hasn't. Expected values come from Cloudflare's reference implementation's published
test vectors (github.com/cloudflare/web-bot-auth, Apache-2.0) and are checked again with an
independent RFC 9421 verifier."""

import asyncio
import base64
import json
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import websockets
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from http_message_signatures import algorithms
from http_message_signatures.resolvers import MappingKeyResolver
from http_message_signatures.signatures import HTTPMessageVerifier

from cloud_computer.chrome import Chrome
from cloud_computer.web_bot_auth import Signer

# RFC 9421 Appendix B.1.4's Ed25519 test key, the one Cloudflare's test vectors sign with.
RFC_9421_SEED = "n4Ni-HpISpVObnQMW0wOhCKROaIKqKtW_2ZYb2p9KcU"
RFC_9421_KEYID = "poqkLGiymh_W0uP6PZFw-dvez3QJT5SolqXBCW38r0U"


def _seed(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def test_a_request_is_signed_as_cloudflares_reference_signs_it() -> None:
    # packages/web-bot-auth/test/test_data/web_bot_auth_architecture_v1.json, its Ed25519
    # vector with a Signature-Agent (the plain-string form Cloudflare verifies).
    nonce = (
        "e8N7S2MFd/qrd6T2R3tdfAuuANngKI7LFtKYI/vowzk4lAZYadIX6wW25MwG7DCT9RUKAJ0qVkU0mEeLElW1qg=="
    )
    signer = Signer(_seed(RFC_9421_SEED), "https://signature-agent.test", lifetime=3600)

    headers = signer.headers(
        "https://example.com/path/to/resource", now=1735689600, nonce=base64.b64decode(nonce)
    )

    assert headers["Signature-Agent"] == '"https://signature-agent.test"'
    assert headers["Signature-Input"] == (
        'sig1=("@authority" "signature-agent");created=1735689600;'
        f'keyid="{RFC_9421_KEYID}";alg="ed25519";expires=1735693200;'
        f'nonce="{nonce}";tag="web-bot-auth"'
    )
    assert headers["Signature"] == (
        "sig1=:jdq0SqOwHdyHr9+r5jw3iYZH6aNGKijYp/EstF4RQTQdi5N5YYKrD+mCT1HA1nZDsi6nJKuHxUi/5Syp3rLWBA==:"
    )


class _Recorded(BaseHTTPRequestHandler):
    """A local site that records every request's path and headers."""

    seen: ClassVar[list[tuple[str, dict[str, str]]]] = []
    # Set once the page, its picture and its API call have all been asked for.
    all_seen: ClassVar[threading.Event] = threading.Event()

    def log_message(self, format: str, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        self.seen.append((self.path, dict(self.headers.items())))
        if {path for path, _ in self.seen} >= {"/", "/picture.png", "/api"}:
            self.all_seen.set()
        if self.path == "/":
            body = (
                b"<img src='/picture.png'><script>"
                b"fetch('/api', {headers: {'Signature-Agent': '\"https://pretender.test\"'}})"
                b"</script>"
            )
            kind = "text/html"
        else:
            body, kind = b"ok", "text/plain"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@dataclass
class _Request:
    method: str
    url: str
    headers: dict[str, str]


def _verified(signer: Signer, request: _Request) -> list[object]:
    """What an RFC 9421 verifier that knows Atlas's public key accepts of `request`."""
    public = Ed25519PrivateKey.from_private_bytes(_seed(RFC_9421_SEED)).public_key()
    verifier = HTTPMessageVerifier(
        signature_algorithm=algorithms.ED25519,  # pyright: ignore[reportPrivateImportUsage] - cryptography exports the name only through this module
        key_resolver=MappingKeyResolver(public_keys={signer.keyid: public}, private_keys={}),
    )
    return list(
        verifier.verify(  # pyright: ignore[reportUnknownMemberType] - its message is untyped
            request,
            expect_tag="web-bot-auth",
            require_components=("@authority", "signature-agent"),
        )
    )


def _browse(
    tmp_path: Path, signer: Signer | None, *, host: str = "signed.example"
) -> dict[str, dict[str, str]]:
    """Chrome opens the local site's page, by a public name Chrome takes to it unless `host`
    names it otherwise; the headers of each request the site saw by path."""
    _Recorded.seen = []
    _Recorded.all_seen = threading.Event()
    site = ThreadingHTTPServer(("127.0.0.1", 0), _Recorded)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    address = f"http://{host}:{site.server_address[1]}"
    resolving = "--host-resolver-rules=MAP signed.example 127.0.0.1"

    async def browsed() -> None:
        browser = Chrome(
            tmp_path / "profile", headless=True, signer=signer, proxy_flags=(resolving,)
        )
        await browser.start()
        try:
            async with websockets.connect(browser.browser_socket) as socket:
                await socket.send(
                    json.dumps(
                        {"id": 1, "method": "Target.createTarget", "params": {"url": address}}
                    )
                )
                assert await asyncio.to_thread(_Recorded.all_seen.wait, 20)
        finally:
            await browser.close()

    try:
        asyncio.run(browsed())
    finally:
        site.shutdown()
    return {path: headers for path, headers in _Recorded.seen}


def test_chrome_signs_its_page_loads_and_api_calls(tmp_path: Path) -> None:
    signer = Signer(_seed(RFC_9421_SEED), "https://atlas.example")

    seen = _browse(tmp_path, signer)

    for path in ("/", "/api"):
        request = _Request("GET", f"http://{seen[path]['Host']}{path}", seen[path])
        assert _verified(signer, request), path
        # The page's own Signature-Agent is replaced, not sent beside Atlas's.
        assert seen[path]["Signature-Agent"] == '"https://atlas.example"'
    # Pictures, scripts and styles go unsigned: a page loads hundreds of them.
    assert "Signature" not in seen["/picture.png"]


def test_chrome_signs_nothing_it_sends_to_the_machine_itself(tmp_path: Path) -> None:
    signer = Signer(_seed(RFC_9421_SEED), "https://atlas.example")

    seen = _browse(tmp_path, signer, host="127.0.0.1")

    assert not any("Signature" in headers for headers in seen.values())


def test_without_a_key_chrome_signs_nothing(tmp_path: Path) -> None:
    seen = _browse(tmp_path, None)

    assert not any("Signature" in headers for headers in seen.values())
    assert seen["/api"]["Signature-Agent"] == '"https://pretender.test"'


def test_the_machines_key_file_turns_signing_on(tmp_path: Path) -> None:
    key_file = tmp_path / "web-bot-auth.json"
    assert Signer.from_file(key_file) is None  # no file: signing is off

    key_file.write_text("not the server's answer")
    assert Signer.from_file(key_file) is None

    key_file.write_text(json.dumps({"key": RFC_9421_SEED, "agent": "https://atlas.example"}))
    signer = Signer.from_file(key_file)
    assert signer is not None
    assert signer.keyid == RFC_9421_KEYID
    assert signer.headers("https://example.com/")["Signature-Agent"] == '"https://atlas.example"'
