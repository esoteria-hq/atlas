"""Scripted fake of OpenAI's Images API (`/images/generations`, and `/images/edits` with its
pictures as multipart parts), served to the real openai SDK through `openai_images.http_client`.

    images.made(usage=Usage(text_in=40, picture_out=4_000))   # the next call answers one PNG
    images.refuse("Your request was rejected by the safety system.")   # the next call is a 400

`requests` records each call: its path, its fields and, for an edit, the pictures it carried.
"""

import base64
import json
from dataclasses import dataclass, field
from email.parser import BytesParser
from email.policy import HTTP
from typing import Any

import httpx2

type Json = dict[str, Any]

# A PNG's signature and header: enough for a picture OpenAI made.
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10\x00\x00\x00\x10\x08\x06made"


@dataclass(frozen=True)
class Usage:
    """What OpenAI reports a call used: text and picture tokens in, picture tokens out."""

    text_in: int = 0
    picture_in: int = 0
    picture_out: int = 0

    def json(self) -> Json:
        return {
            "input_tokens": self.text_in + self.picture_in,
            "input_tokens_details": {"text_tokens": self.text_in, "image_tokens": self.picture_in},
            "output_tokens": self.picture_out,
            "output_tokens_details": {"text_tokens": 0, "image_tokens": self.picture_out},
            "total_tokens": self.text_in + self.picture_in + self.picture_out,
        }


@dataclass(frozen=True)
class Sent:
    """One call to the fake: its path, its fields, and each picture an edit carried (name, media
    type, bytes)."""

    path: str
    fields: Json
    pictures: list[tuple[str, str, bytes]] = field(default_factory=list[tuple[str, str, bytes]])


# What a made picture used unless a test says otherwise.
USED = Usage(text_in=40, picture_out=4_000)


@dataclass
class FakeImages:
    requests: list[Sent] = field(default_factory=list[Sent])
    _answers: list[httpx2.Response] = field(default_factory=list[httpx2.Response])
    _unreachable: bool = False

    def made(self, *, usage: Usage | None = USED) -> None:
        body: Json = {
            "created": 1_790_000_000,
            "data": [{"b64_json": base64.b64encode(PNG).decode()}],
            "output_format": "png",
        }
        if usage is not None:
            body["usage"] = usage.json()
        self._answers.append(httpx2.Response(200, json=body))

    def refuse(self, message: str) -> None:
        error = {
            "message": message,
            "type": "image_generation_user_error",
            "code": "moderation_blocked",
        }
        self._answers.append(httpx2.Response(400, json={"error": error}))

    def unreachable(self) -> None:
        """Every call from now on fails to connect: OpenAI never answers."""
        self._unreachable = True

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(_sent(request))
        if self._unreachable:
            raise httpx2.ConnectError("OpenAI is out of reach", request=request)
        if not self._answers:
            return httpx2.Response(400, json={"error": {"message": "unscripted image call"}})
        return self._answers.pop(0)

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.answer))


def _sent(request: httpx2.Request) -> Sent:
    content = request.read()
    kind = request.headers.get("content-type", "")
    if not kind.startswith("multipart/form-data"):
        return Sent(request.url.path, json.loads(content))
    message = BytesParser(policy=HTTP).parsebytes(
        b"Content-Type: " + kind.encode() + b"\r\n\r\n" + content
    )
    fields: Json = {}
    pictures: list[tuple[str, str, bytes]] = []
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        data = part.get_payload(decode=True)
        assert isinstance(name, str) and isinstance(data, bytes)
        if part.get_filename():
            pictures.append((part.get_filename() or "", part.get_content_type(), data))
        else:
            fields[name] = data.decode()
    return Sent(request.url.path, fields, pictures)
