"""Stand-in image providers, served through `image_providers.http_client`: OpenAI, Google Gemini,
xAI, Black Forest Labs and OpenRouter, each answering a key check and a picture request in the
shape its docs show (the shapes `tests/integrations/test_image_providers.py` pins), and refusing
any key but `GOOD_KEY` as that provider does. Every picture is `picture()`, a PNG drawn here.

    providers = FakeImageProviders()
    monkeypatch.setattr(image_providers, "http_client", providers.client)
    providers.asked   # "POST api.x.ai/v1/images/generations", ... in order

OpenRouter's sign-in is here too (`openrouter.ai/docs/guides/overview/auth/oauth`, read
2026-12-23): `approve(page)` is the user pressing Authorize on its page and answers the code their
browser brings back, which its exchange takes once, with the verifier of that page's challenge.
`credit` is what the account behind the key has.
"""

import base64
import hashlib
import io
import json
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import parse_qs, urlsplit

import httpx2
from PIL import Image, ImageDraw

GOOD_KEY = "sk-verify-image-key-that-works"
_POLLING = "https://api.bfl.ai/v1/get_result?id=stand-in"
_SAMPLE = "https://delivery.bfl.ai/stand-in/sample.png"


def picture() -> bytes:
    """A 512 px square PNG: a fox's orange head on snow under a blue sky."""
    canvas = Image.new("RGB", (512, 512), (120, 170, 220))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 360, 512, 512), fill=(245, 248, 252))
    draw.polygon([(176, 170), (226, 250), (150, 250)], fill=(214, 96, 32))
    draw.polygon([(336, 170), (362, 250), (286, 250)], fill=(214, 96, 32))
    draw.ellipse((166, 210, 346, 370), fill=(224, 110, 40))
    draw.polygon([(206, 300), (306, 300), (256, 370)], fill=(250, 244, 236))
    draw.ellipse((214, 262, 234, 282), fill=(30, 30, 30))
    draw.ellipse((278, 262, 298, 282), fill=(30, 30, 30))
    draw.ellipse((246, 352, 266, 368), fill=(30, 30, 30))
    out = io.BytesIO()
    canvas.save(out, "PNG")
    return out.getvalue()


def _b64() -> str:
    return base64.b64encode(picture()).decode()


def _key(request: httpx2.Request) -> str:
    for name in ("x-goog-api-key", "x-key"):
        if name in request.headers:
            return request.headers[name]
    return request.headers.get("authorization", "").removeprefix("Bearer ")


def _refused(host: str) -> httpx2.Response:
    """Each provider's answer to a key it doesn't take."""
    match host:
        case "generativelanguage.googleapis.com":
            return httpx2.Response(
                400,
                json={
                    "error": {
                        "code": 400,
                        "message": "API key not valid. Please pass a valid API key.",
                        "status": "INVALID_ARGUMENT",
                        "details": [{"reason": "API_KEY_INVALID"}],
                    }
                },
            )
        case "api.x.ai":
            return httpx2.Response(
                400, json={"code": "invalid-argument", "error": "Incorrect API key provided."}
            )
        case "api.bfl.ai":
            return httpx2.Response(403, json={"detail": "Not authenticated"})
        case _:
            return httpx2.Response(401, json={"error": {"message": "Incorrect API key provided"}})


# The account behind an OpenRouter key: with credit, never having bought any, its credit spent, the
# key's own limit spent, or too many pictures in the making for a small balance.
type Credit = Literal["paid", "never_bought", "spent", "key_limit", "busy"]

_LIMIT_SOURCE: dict[Credit, str] = {
    "never_bought": "openrouter_credits",
    "spent": "openrouter_credits",
    "key_limit": "openrouter_key_limit",
    "busy": "openrouter_in_flight_budget",
}


def _challenge_of(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


@dataclass
class FakeImageProviders:
    asked: list[str] = field(default_factory=list[str])
    credit: Credit = "paid"
    # Each code OpenRouter handed out and not yet traded, with its page's challenge.
    codes: dict[str, str] = field(default_factory=dict[str, str])
    keys_made: int = 0
    # Whether OpenRouter's exchange answers at all, and whether every code is over 10 minutes old.
    unreachable: bool = False
    expired: bool = False

    def approve(self, page: str) -> str:
        """The user presses Authorize on OpenRouter's `page`: the code their browser returns."""
        [challenge] = parse_qs(urlsplit(page).query)["code_challenge"]
        code = f"or-code-{len(self.codes) + self.keys_made + 1}"
        self.codes[code] = challenge
        return code

    def _exchanged(self, request: httpx2.Request) -> httpx2.Response:
        if self.unreachable:
            raise httpx2.ConnectError("no route to OpenRouter", request=request)
        asked = json.loads(request.content)
        if asked["code"] not in self.codes:
            return _error(400, "Invalid code")
        if self.expired:
            return _error(403, "Authorization code expired")
        if self.codes[asked["code"]] != _challenge_of(asked["code_verifier"]):
            return _error(403, "Invalid code or code_verifier")
        del self.codes[asked["code"]]
        self.keys_made += 1
        return httpx2.Response(200, json={"key": GOOD_KEY, "user_id": "user_stand_in"})

    def _no_credit(self) -> httpx2.Response:
        said = "This request requires more credits."
        return _error(402, said, {"limit_source": _LIMIT_SOURCE[self.credit]})

    def client(self, timeout: float = 0) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.answer))

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        host, path = request.url.host, request.url.path
        self.asked.append(f"{request.method} {host}{path}")
        if host == "delivery.bfl.ai":
            return httpx2.Response(200, content=picture(), headers={"content-type": "image/png"})
        if path == "/api/v1/auth/keys":
            return self._exchanged(request)
        if _key(request) != GOOD_KEY:
            return _refused(host)
        if request.method == "GET" and path != "/v1/get_result":
            return httpx2.Response(200, json=_checked(host, self.credit))
        if host == "openrouter.ai" and self.credit != "paid":
            return self._no_credit()
        return httpx2.Response(200, json=_made(host, path))


def _error(status: int, message: str, metadata: dict[str, str] | None = None) -> httpx2.Response:
    """An error as OpenRouter writes one."""
    error = {"code": status, "message": message, **({"metadata": metadata} if metadata else {})}
    return httpx2.Response(status, json={"error": error})


def _checked(host: str, credit: Credit = "paid") -> Any:
    """Each provider's free read for a key that works."""
    match host:
        case "api.x.ai":
            return {"api_key_blocked": False, "api_key_disabled": False, "team_blocked": False}
        case "api.bfl.ai":
            return {"credits": 100}
        case "openrouter.ai":
            left = 0 if credit == "key_limit" else 5
            free = credit == "never_bought"
            return {"data": {"limit": 5, "limit_remaining": left, "is_free_tier": free}}
        case _:
            return {"data": [], "models": []}


def _made(host: str, path: str) -> Any:
    """Each provider's answer to a picture asked for."""
    match host:
        case "api.openai.com":
            usage = {"input_tokens": 40, "input_tokens_details": {"text_tokens": 40}}
            return {"data": [{"b64_json": _b64()}], "usage": {**usage, "output_tokens": 1_056}}
        case "generativelanguage.googleapis.com":
            part = {"inlineData": {"mimeType": "image/png", "data": _b64()}}
            return {"candidates": [{"content": {"parts": [part]}}]}
        case "api.x.ai":
            picture_made = {"b64_json": _b64(), "mime_type": "image/png"}
            return {"data": [picture_made], "usage": {"cost_in_usd_ticks": 400_000_000}}
        case "api.bfl.ai" if path == "/v1/get_result":
            return {"status": "Ready", "result": {"sample": _SAMPLE}}
        case "api.bfl.ai":
            return {"id": "stand-in", "polling_url": _POLLING, "cost": 3}
        case _:
            return {
                "data": [{"b64_json": _b64(), "media_type": "image/png"}],
                "usage": {"cost": 0.034},
            }
