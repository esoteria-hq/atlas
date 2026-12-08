"""Stand-in image providers, served through `image_providers.http_client`: OpenAI, Google Gemini,
xAI, Black Forest Labs and OpenRouter, each answering a key check and a picture request in the
shape its docs show (the shapes `tests/integrations/test_image_providers.py` pins), and refusing
any key but `GOOD_KEY` as that provider does. Every picture is `picture()`, a PNG drawn here.

    providers = FakeImageProviders()
    monkeypatch.setattr(image_providers, "http_client", providers.client)
    providers.asked   # "POST api.x.ai/v1/images/generations", ... in order
"""

import base64
import io
from dataclasses import dataclass, field
from typing import Any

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


@dataclass
class FakeImageProviders:
    asked: list[str] = field(default_factory=list[str])

    def client(self, timeout: float = 0) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.answer))

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        host, path = request.url.host, request.url.path
        self.asked.append(f"{request.method} {host}{path}")
        if host == "delivery.bfl.ai":
            return httpx2.Response(200, content=picture(), headers={"content-type": "image/png"})
        if _key(request) != GOOD_KEY:
            return _refused(host)
        if request.method == "GET" and path != "/v1/get_result":
            return httpx2.Response(200, json=_checked(host))
        return httpx2.Response(200, json=_made(host, path))


def _checked(host: str) -> Any:
    """Each provider's free read for a key that works."""
    match host:
        case "api.x.ai":
            return {"api_key_blocked": False, "api_key_disabled": False, "team_blocked": False}
        case "api.bfl.ai":
            return {"credits": 100}
        case "openrouter.ai":
            return {"data": {"limit": None, "usage": 0}}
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
