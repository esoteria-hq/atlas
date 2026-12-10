"""A picture on the web fetched by the engine itself, for a profile with no cloud computer to
download it to (attach the file, never make the client load a remote address).
Public https hosts only, every redirect too (`public_address.PublicOnly`), and only a PNG, JPEG,
GIF or WebP by its own first bytes, within the attachment limit."""

import mimetypes
from urllib.parse import urlparse

import httpx

from atlas.integrations.public_address import PublicOnly

_SECONDS = 30.0
# Who is asking, as Wikimedia's policy requires of a program: it refuses httpx's own name (403).
USER_AGENT = "Atlas/1.0 (+https://esoteria.ai)"
# Each kept picture's media type by the bytes it starts with.
_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


class NotAPicture(ValueError):
    """The address gave no picture Atlas keeps; the message says why in the user's words."""


def transport() -> httpx.AsyncBaseTransport:
    """How a picture is fetched: public https hosts only. A test stands in its own."""
    return PublicOnly()


def _media_type(start: bytes) -> str | None:
    if start[:4] == b"RIFF" and start[8:12] == b"WEBP":
        return "image/webp"
    return next((kind for magic, kind in _SIGNATURES if start.startswith(magic)), None)


async def download(url: str, most_bytes: int) -> tuple[str, str, bytes]:
    """The picture at `url`: a file name for it, its media type and its bytes. Raises NotAPicture
    when it can't be fetched, isn't a picture or is bigger than `most_bytes`; httpx.HTTPError
    when a host on the way isn't public."""
    if urlparse(url).scheme != "https":
        raise NotAPicture("Only a picture at an https address can be kept.")
    async with (
        httpx.AsyncClient(
            timeout=_SECONDS, follow_redirects=True, trust_env=False, transport=transport()
        ) as http,
        http.stream("GET", url, headers={"Accept": "image/*", "User-Agent": USER_AGENT}) as answer,
    ):
        if answer.status_code != 200:
            raise NotAPicture(f"The picture's address answered {answer.status_code}.")
        held = bytearray()
        media_type: str | None = None
        async for chunk in answer.aiter_bytes():
            held += chunk
            if media_type is None and len(held) >= 16:
                media_type = _media_type(bytes(held[:16]))
                if media_type is None:
                    raise NotAPicture("The address didn't give a PNG, JPEG, GIF or WebP picture.")
            if len(held) > most_bytes:
                raise NotAPicture(f"The picture is bigger than {most_bytes // 1_000_000} MB.")
        stem = answer.url.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    if media_type is None:
        media_type = _media_type(bytes(held[:16]))
    if media_type is None:
        raise NotAPicture("The address didn't give a PNG, JPEG, GIF or WebP picture.")
    extension = mimetypes.guess_extension(media_type) or ".png"
    return (stem or "picture") + extension, media_type, bytes(held)
