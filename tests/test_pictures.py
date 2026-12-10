"""Pictures as the model takes them: at most 2048 pixels on its long side, upright, JPEG or, with
transparency, PNG."""

import base64
import io
import struct
import zlib
from functools import cache

import pillow_heif
import pytest
from PIL import Image

from atlas import pictures

RED = (200, 30, 30)


def saved(kind: str, size: tuple[int, int], mode: str = "RGB", **options: object) -> bytes:
    """A picture of `size` in one colour, saved as `kind` (a Pillow format name)."""
    colour = {"RGBA": (*RED, 128), "L": 90, "I;16": 30_000, "1": 1}.get(mode, RED)
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, kind, **options)
    return out.getvalue()


@cache
def iphone_photo() -> bytes:
    """A portrait photo as an iPhone saves it: HEIC, 1536 by 2560. Encoding HEIC is slow, so
    once."""
    out = io.BytesIO()
    photo = pillow_heif.from_pillow(Image.new("RGB", (1536, 2560), RED))
    photo.save(out, quality=10)  # pyright: ignore[reportUnknownMemberType] - Pillow leaves save's options untyped
    return out.getvalue()


def opened(prepared: pictures.Picture) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(prepared.data)))


@pytest.mark.parametrize(
    ("kind", "media_type"),
    [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp"), ("GIF", "image/gif")],
)
def test_a_picture_the_model_takes_within_size_goes_as_it_is(kind: str, media_type: str) -> None:
    content = saved(kind, (640, 480))

    prepared = pictures.for_model(content)

    assert prepared == pictures.Picture(media_type, base64.b64encode(content).decode())


def test_a_large_photo_is_shrunk_to_2048_pixels_on_its_long_side_as_a_jpeg() -> None:
    prepared = pictures.for_model(saved("JPEG", (4032, 3024)))

    shown = opened(prepared)
    assert (prepared.media_type, shown.format, shown.size) == ("image/jpeg", "JPEG", (2048, 1536))


def test_a_tall_picture_is_shrunk_by_its_height() -> None:
    shown = opened(pictures.for_model(saved("PNG", (1000, 6000))))

    assert shown.size == (341, 2048)


def test_an_iphone_photo_becomes_a_jpeg_upright_and_within_size() -> None:
    prepared = pictures.for_model(iphone_photo())

    shown = opened(prepared)
    assert (prepared.media_type, shown.format, shown.size) == ("image/jpeg", "JPEG", (1229, 2048))


@pytest.mark.parametrize(("kind", "mode"), [("TIFF", "RGB"), ("BMP", "RGB"), ("TIFF", "1")])
def test_a_tiff_or_a_bmp_becomes_a_jpeg_even_when_small(kind: str, mode: str) -> None:
    prepared = pictures.for_model(saved(kind, (800, 600), mode))

    shown = opened(prepared)
    assert (prepared.media_type, shown.format, shown.size) == ("image/jpeg", "JPEG", (800, 600))


def test_a_sixteen_bit_grey_scan_keeps_its_greys() -> None:
    shown = opened(pictures.for_model(saved("TIFF", (300, 200), "I;16")))

    grey = shown.convert("L").getpixel((10, 10))
    assert isinstance(grey, int) and 110 <= grey <= 124


def test_a_large_picture_with_transparency_stays_a_png_that_keeps_it() -> None:
    prepared = pictures.for_model(saved("PNG", (5000, 1000), "RGBA"))

    shown = opened(prepared)
    assert (prepared.media_type, shown.format, shown.size) == ("image/png", "PNG", (2048, 410))
    assert shown.mode == "RGBA" and shown.getchannel("A").getextrema() == (128, 128)


def test_a_large_picture_whose_transparency_is_all_opaque_becomes_a_jpeg() -> None:
    out = io.BytesIO()
    Image.new("RGBA", (3000, 2000), (*RED, 255)).save(out, "PNG")

    prepared = pictures.for_model(out.getvalue())

    assert (prepared.media_type, opened(prepared).size) == ("image/jpeg", (2048, 1365))


def test_a_photo_taken_sideways_is_turned_upright() -> None:
    exif = Image.Exif()
    exif[0x0112] = 6  # Stored on its side: shown turned a quarter clockwise.
    content = saved("JPEG", (300, 200), exif=exif.tobytes())

    shown = opened(pictures.for_model(content))

    assert shown.size == (200, 300) and shown.getexif().get(0x0112, 1) == 1


def test_a_cmyk_jpeg_becomes_an_rgb_jpeg() -> None:
    out = io.BytesIO()
    Image.new("CMYK", (100, 100), (0, 200, 200, 0)).save(out, "JPEG")

    shown = opened(pictures.for_model(out.getvalue()))

    assert (shown.format, shown.mode) == ("JPEG", "RGB")


def test_an_animated_gif_goes_as_its_first_frame() -> None:
    out = io.BytesIO()
    frames = [Image.new("RGB", (64, 64), colour) for colour in (RED, (30, 30, 200))]
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=100)

    prepared = pictures.for_model(out.getvalue())

    shown = opened(prepared)
    assert prepared.media_type == "image/jpeg" and getattr(shown, "n_frames", 1) == 1


def test_bytes_that_arent_a_picture_are_unreadable() -> None:
    with pytest.raises(pictures.Unreadable, match="aren't a picture Atlas can read"):
        pictures.for_model(b"not a picture at all")


def test_a_picture_of_a_kind_atlas_doesnt_read_is_unreadable() -> None:
    with pytest.raises(pictures.Unreadable, match="aren't a picture Atlas can read"):
        pictures.for_model(saved("PPM", (64, 64)))


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def test_a_picture_with_too_many_pixels_is_unreadable_before_it_is_decoded() -> None:
    png = b"\x89PNG\r\n\x1a\n" + b"".join(
        (
            _chunk(b"IHDR", struct.pack(">IIBBBBB", 20_000, 10_000, 8, 2, 0, 0, 0)),
            _chunk(b"IDAT", zlib.compress(b"")),
            _chunk(b"IEND", b""),
        )
    )

    with pytest.raises(pictures.Unreadable, match="too many pixels"):
        pictures.for_model(png)


def test_a_picture_given_in_base64_is_prepared_as_its_bytes_are() -> None:
    content = saved("JPEG", (4032, 3024))

    from_base64 = pictures.for_model(base64.b64encode(content).decode())

    assert from_base64 == pictures.for_model(content)


def test_base64_that_isnt_is_unreadable() -> None:
    with pytest.raises(pictures.Unreadable, match="aren't a picture Atlas can read"):
        pictures.for_model("not base64 at all!")


@pytest.mark.anyio
async def test_a_picture_is_prepared_off_the_event_loop_as_the_model_takes_it() -> None:
    content = saved("TIFF", (800, 600))

    prepared = await pictures.prepared(base64.b64encode(content).decode())

    assert prepared == pictures.for_model(content)
    assert (prepared.media_type, opened(prepared).format) == ("image/jpeg", "JPEG")


@pytest.mark.anyio
async def test_a_picture_atlas_cant_open_is_unreadable_off_the_event_loop_too() -> None:
    with pytest.raises(pictures.Unreadable, match="aren't a picture Atlas can read"):
        await pictures.prepared(b"not a picture at all")


def _textured_png(size: tuple[int, int], *, alpha: int | None = None) -> bytes:
    """A smooth photo/UI-like PNG with subtle grain (> 100 KB as lossless PNG, compact as JPEG)."""
    import numpy as np

    width, height = size
    rng = np.random.default_rng(42)
    y = np.linspace(0, 220, height, dtype=np.float32)[:, None]
    x = np.linspace(0, 220, width, dtype=np.float32)[None, :]
    r = np.clip(x * 0.8 + y * 0.2 + rng.normal(0, 6, (height, width)), 0, 255).astype(np.uint8)
    g = np.clip(y * 0.7 + (x * 0.3) + rng.normal(0, 6, (height, width)), 0, 255).astype(np.uint8)
    b = np.clip(220 - x * 0.5 + rng.normal(0, 6, (height, width)), 0, 255).astype(np.uint8)
    if alpha is not None:
        a = np.full((height, width), alpha, dtype=np.uint8)
        arr = np.stack([r, g, b, a], axis=-1)
        image = Image.fromarray(arr, mode="RGBA")
    else:
        arr = np.stack([r, g, b], axis=-1)
        image = Image.fromarray(arr, mode="RGB")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.mark.parametrize("alpha", [None, 255], ids=["rgb", "rgba-opaque"])
def test_a_large_opaque_png_within_long_side_is_reencoded_to_smaller_jpeg(
    alpha: int | None,
) -> None:
    original = _textured_png((1920, 1080), alpha=alpha)
    assert len(original) > pictures.LARGE_PNG_BYTES

    prepared = pictures.for_model(original)

    assert prepared.media_type == "image/jpeg"
    decoded = base64.b64decode(prepared.data)
    assert len(decoded) < len(original) * 0.35
    shown = opened(prepared)
    assert (shown.format, shown.size) == ("JPEG", (1920, 1080))


def test_a_large_transparent_png_within_long_side_stays_byte_identical_png() -> None:
    original = _textured_png((1280, 720), alpha=180)
    assert len(original) > pictures.LARGE_PNG_BYTES

    prepared = pictures.for_model(original)

    assert prepared == pictures.Picture("image/png", base64.b64encode(original).decode())
