"""A provider callback's raw body is read whole, and only up to its bound, before verification."""

from starlette.requests import Request


async def read(request: Request, most: int) -> bytes | None:
    """The whole body, or None as soon as it passes `most` bytes."""
    raw = bytearray()
    async for part in request.stream():
        if len(raw) + len(part) > most:
            return None
        raw.extend(part)
    return bytes(raw)
