"""A video link the user pasted, as the watchVideo Subagent takes it
(.scratch/files-and-documents/issues/10-video-links.md): a public YouTube link goes to Gemini as the
link itself; a link to a video file is downloaded within the attachment limit, from public https
hosts only, every redirect too (`public_address.PublicOnly`); any other page (Loom, Vimeo) is the
cloud computer's to open."""

import mimetypes
from typing import Literal
from urllib.parse import urlparse

import httpx

from atlas.integrations.public_address import PublicOnly
from atlas.pictures import YOUTUBE_LINK

# What a YouTube link travels as to the video model, which fetches it itself.
YOUTUBE = YOUTUBE_LINK

_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
_VIDEO_ENDINGS = (".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi")
# What a file store answers for any file it doesn't type, a video among them.
_UNTYPED = ("", "application/octet-stream", "binary/octet-stream")
_SECONDS = 60.0

type Kind = Literal["youtube", "file", "page"]


def transport() -> httpx.AsyncBaseTransport:
    """How a video link is fetched: public https hosts only. A test stands in its own."""
    return PublicOnly()


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=_SECONDS, follow_redirects=True, trust_env=False, transport=transport()
    )


def kind_of(url: str) -> Kind:
    """What the link is: a YouTube video, a video file, or a page to open."""
    parsed = urlparse(url)
    if parsed.hostname in _YOUTUBE_HOSTS:
        return "youtube"
    if parsed.path.lower().endswith(_VIDEO_ENDINGS):
        return "file"
    return "page"


async def download(url: str, most_bytes: int) -> tuple[str, str, bytes]:
    """The video file at `url`: its name and media type as the address it ends at answers them
    (after any redirect), and its bytes. ValueError when it isn't a video, can't be fetched or
    is bigger than `most_bytes`; httpx.HTTPError when a host on the way isn't public."""
    async with client() as http, http.stream("GET", url) as answer:
        if answer.status_code != 200:
            raise ValueError(f"The link answered {answer.status_code}.")
        name = answer.url.path.rsplit("/", 1)[-1]
        media_type = answer.headers.get("content-type", "").split(";")[0].strip().lower()
        if media_type in _UNTYPED and name.lower().endswith(_VIDEO_ENDINGS):
            media_type = mimetypes.guess_type(name)[0] or ""
        if not media_type.startswith("video/"):
            raise ValueError("The link isn't a video file.")
        held = bytearray()
        async for chunk in answer.aiter_bytes():
            held += chunk
            if len(held) > most_bytes:
                raise ValueError(f"The video is bigger than {most_bytes // 1_000_000} MB.")
    return (
        name or "video" + (mimetypes.guess_extension(media_type) or ".mp4"),
        media_type,
        bytes(held),
    )
