"""Pictures as the model takes them: any picture Atlas reads (PNG, JPEG, GIF, WebP, HEIC and HEIF,
TIFF, BMP) shrunk to fit 2048 pixels on its long side, turned upright, and sent as JPEG, or PNG
when it has transparency; one already PNG, JPEG, WebP or a still GIF, upright and within size
goes as it is. `Picture` is a picture for the model, which a message and a look carry. A deck's
slide takes a picture the same way (`for_a_slide`). Imports nothing of Atlas, so the store, the
harness, the API and Compose all prepare pictures here."""

import asyncio
import base64
import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageOps


# Optional HEIC and HEIF support (an iPhone's photos) via the `heic` extra (`pillow-heif`, whose
# binary wheels bundle libheif/libde265 LGPLv3 and x265 GPLv2: see THIRD_PARTY_NOTICES.md).
def _register_heif() -> bool:
    try:
        from pillow_heif import (
            register_heif_opener,  # pyright: ignore[reportUnknownVariableType] - pillow-heif leaves the opener's options untyped
        )
    except ImportError:
        return False
    register_heif_opener()
    return True


_HEIF_AVAILABLE = _register_heif()

LONG_SIDE = 2048
JPEG_QUALITY = 85
LARGE_PNG_BYTES = 100 * 1024
LARGE_PNG_JPEG_QUALITY = 80
# The kinds Atlas reads, by Pillow's format name; Pillow opens many more (EPS through Ghostscript).
_READ = (
    ("PNG", "JPEG", "GIF", "WEBP", "HEIF", "TIFF", "BMP")
    if _HEIF_AVAILABLE
    else ("PNG", "JPEG", "GIF", "WEBP", "TIFF", "BMP")
)
# The pictures the model takes as they are, by the format Pillow reads them as.
_TAKEN = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp", "GIF": "image/gif"}
# The pictures a slide holds as they are (python-pptx places them, PowerPoint and LibreOffice
# draw them), and the ones redrawn as one of those for it: python-pptx places no WebP or HEIC,
# and an iPhone's photos are HEIC.
_ON_A_SLIDE = ("PNG", "JPEG", "GIF")
_REDRAWN_FOR_A_SLIDE = ("WEBP", "HEIF")
# EXIF's orientation tag, and its value for a picture stored upright.
_ORIENTATION, _UPRIGHT = 0x0112, 1
# Pillow shrinks a palette or one-bit picture by nearest pixel, which breaks up small text.
_SHRUNK_COARSELY = ("P", "1")
# A 16-bit grey picture (a scanner's): Pillow clips it to 8 bits rather than scaling it.
_SIXTEEN_BIT = ("I;16", "I;16B", "I;16L", "I;16N")


class Unreadable(ValueError):
    """The bytes aren't a picture Atlas can open; the message says why, in words for the model
    and the user."""


# A YouTube video the video model fetches itself: a Picture of this type carries the link as data.
YOUTUBE_LINK = "video/x-youtube-link"


@dataclass(frozen=True)
class VideoSegment:
    """Optional time-bounded slice and resolution hint carried alongside a video attachment."""

    start_seconds: float | None = None
    end_seconds: float | None = None
    fps: float | None = None
    duration_seconds: float | None = None
    low_resolution: bool = False


@dataclass(frozen=True)
class Picture:
    """A picture for the model, sent with a user message on one run only or shown in a look;
    never stored."""

    media_type: str
    # Base64 of the picture's bytes, as a request carries them.
    data: str
    # Optional timing and resolution controls for long-video playback (Gemini).
    video: VideoSegment | None = None


def for_model(content: bytes | str) -> Picture:
    """`content`, a picture of any kind Atlas reads (its bytes, or their base64 as a request
    carries them), as the model takes it. Its kind is read from the bytes, never from a name or
    a stated media type. CPU-bound: async code awaits `prepared`.

    Raises Unreadable when the bytes aren't a picture Atlas can open.
    """
    try:
        # Base64 that isn't raises binascii.Error, a ValueError.
        raw = content if isinstance(content, bytes) else base64.b64decode(content, validate=True)
        with Image.open(io.BytesIO(raw), formats=_READ) as picture:
            if _as_it_is(picture):
                if picture.format == "PNG" and len(raw) > LARGE_PNG_BYTES:
                    smaller = _smaller_opaque_jpeg(picture, len(raw))
                    if smaller is not None:
                        return smaller
                kept = content if isinstance(content, str) else base64.b64encode(raw).decode()
                return Picture(_TAKEN[str(picture.format)], kept)
            return _redrawn(picture)
    except Image.DecompressionBombError as error:
        raise Unreadable("it has too many pixels to open") from error
    except (OSError, ValueError) as error:
        raise Unreadable("its bytes aren't a picture Atlas can read") from error


def for_a_slide(content: bytes) -> bytes:
    """`content` as a deck's slide holds it: a PNG, JPEG or GIF as it is; a WebP, HEIC or HEIF
    redrawn as `for_model` redraws one (upright, within `LONG_SIDE`, a JPEG, or a PNG when it has
    transparency). Its kind is read from the bytes. CPU-bound.

    Raises Unreadable for any other bytes.
    """
    try:
        with Image.open(io.BytesIO(content), formats=_ON_A_SLIDE + _REDRAWN_FOR_A_SLIDE) as picture:
            if picture.format in _ON_A_SLIDE:
                return content
            return base64.b64decode(_redrawn(picture).data)
    except Image.DecompressionBombError as error:
        raise Unreadable("it has too many pixels to open") from error
    except (OSError, ValueError) as error:
        raise Unreadable("its bytes aren't a picture a slide can hold") from error


async def prepared(content: bytes | str) -> Picture:
    """`for_model` off the event loop: how async code prepares a picture. Raises Unreadable."""
    return await asyncio.to_thread(for_model, content)


def _as_it_is(picture: Image.Image) -> bool:
    return (
        picture.format in _TAKEN
        and picture.mode != "CMYK"
        and not getattr(picture, "is_animated", False)
        and max(picture.size) <= LONG_SIDE
        and picture.getexif().get(_ORIENTATION, _UPRIGHT) == _UPRIGHT
    )


def _smaller_opaque_jpeg(picture: Image.Image, original_bytes: int) -> Picture | None:
    if _has_transparency(picture):
        return None
    opaque = _opaque(picture)
    encoded = _encode(opaque, "JPEG", quality=LARGE_PNG_JPEG_QUALITY, optimize=True)
    if len(encoded) < original_bytes:
        return Picture("image/jpeg", base64.b64encode(encoded).decode())
    return None


def _has_transparency(picture: Image.Image) -> bool:
    if not picture.has_transparency_data:
        return False
    clear = picture.convert("RGBA")
    lowest, _ = clear.getchannel("A").getextrema()
    return isinstance(lowest, int) and lowest < 255


def _opaque(picture: Image.Image) -> Image.Image:
    if picture.mode in _SIXTEEN_BIT:
        return picture.convert("I").point(lambda value: value / 256).convert("L")
    return picture if picture.mode in ("RGB", "L") else picture.convert("RGB")


def _redrawn(picture: Image.Image) -> Picture:
    if picture.mode in _SIXTEEN_BIT:
        picture = picture.convert("I").point(lambda value: value / 256).convert("L")
    elif picture.mode in _SHRUNK_COARSELY:
        picture = picture.convert("RGBA" if picture.has_transparency_data else "RGB")
    # The box is square, so shrinking before turning upright fits the same; a JPEG then decodes
    # at a reduced scale.
    picture.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
    upright = ImageOps.exif_transpose(picture)
    if upright.has_transparency_data:
        clear = upright.convert("RGBA")
        lowest, _ = clear.getchannel("A").getextrema()
        if isinstance(lowest, int) and lowest < 255:
            return Picture("image/png", _saved(clear, "PNG", optimize=True))
    opaque = upright if upright.mode in ("RGB", "L") else upright.convert("RGB")
    return Picture("image/jpeg", _saved(opaque, "JPEG", quality=JPEG_QUALITY, optimize=True))


def _encode(picture: Image.Image, kind: str, **options: int | bool) -> bytes:
    saved = io.BytesIO()
    picture.save(saved, kind, **options)
    return saved.getvalue()


def _saved(picture: Image.Image, kind: str, **options: int | bool) -> str:
    return base64.b64encode(_encode(picture, kind, **options)).decode()


def small_jpeg(data: str, side: int) -> str:
    """A picture (base64) at most `side` pixels long, as a JPEG in base64, to show while the real
    one is on its way. CPU-bound. Raises Unreadable."""
    seen = _rgb(base64.b64decode(data))
    seen.thumbnail((side, side))
    return _saved(seen, "JPEG", quality=JPEG_QUALITY)


# A pixel moved when its colour did by more than this in any channel, of 255: more than a JPEG's
# noise, less than a shade a person would notice.
_MOVED = 20
_PIXELS_TO_A_CELL = 6


def moved_by_cell(before: bytes, after: str, columns: int, rows: int) -> list[float]:
    """How much of each cell of a grid laid over two pictures (the second in base64) differs, from
    0 to 1, row by row. CPU-bound. Raises Unreadable."""
    size = (columns * _PIXELS_TO_A_CELL, rows * _PIXELS_TO_A_CELL)
    old, new = (
        _rgb(content).resize(size, Image.Resampling.BOX)
        for content in (before, base64.b64decode(after))
    )
    red, green, blue = ImageChops.difference(old, new).split()
    most = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    changed = most.point([0] * (_MOVED + 1) + [255] * (255 - _MOVED))
    # A cell's mean is the share of its pixels that moved.
    shares = changed.resize((columns, rows), Image.Resampling.BOX).tobytes()
    return [share / 255 for share in shares]


def dimensions_of_file(path: Path) -> tuple[int, int]:
    """Return `(width, height)` for a PNG, JPEG, or WebP file, or `(0, 0)` when unreadable."""
    try:
        with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as picture:
            width, height = picture.size
            return int(width), int(height)
    except (OSError, ValueError, Image.DecompressionBombError):
        return (0, 0)


def _rgb(content: bytes) -> Image.Image:
    try:
        with Image.open(io.BytesIO(content), formats=_READ) as picture:
            return picture.convert("RGB")
    except Image.DecompressionBombError as error:
        raise Unreadable("it has too many pixels to open") from error
    except (OSError, ValueError) as error:
        raise Unreadable("its bytes aren't a picture Atlas can read") from error


def window_region(data: bytes, box: tuple[float, float, float, float]) -> bytes:
    """An in-memory detail of a decoded Compose window. The caller keeps the original on error."""
    x, y, right, bottom = box
    if not (0 <= x < right <= 1 and 0 <= y < bottom <= 1):
        raise ValueError("Invalid window region")
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
        left, top = int(x * image.width), int(y * image.height)
        end, base = int(right * image.width), int(bottom * image.height)
        if end <= left or base <= top:
            raise ValueError("Empty window region")
        with image.crop((left, top, end, base)) as field:
            return _encode(field, "PNG")
