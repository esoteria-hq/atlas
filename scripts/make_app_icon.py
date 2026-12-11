"""Writes every file the app shows the Atlas logo from, out of esoteria.ai's own logo files.

The logo is always the dark tile with its light (a slanted line, ember to white to ice, its rays
fanning right), on a light background as on a dark one. The sources in desktop/build/logo/ are the
website's (esoteria-site, atlas-site/src/v4/img/): its 16 and 32 px icons, drawn for those sizes;
its 256 px icon; and the 1280 px master render of the light it was made from. Every size is the
nearest source shrunk, never one enlarged, so no size is soft. After writing, each file's sha256
goes in desktop/scripts/brand-kit.json ("own"), which scripts/check-brand.mjs checks.

    uv run python scripts/make_app_icon.py
"""

import base64
import hashlib
import io
import json
import struct
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageDraw

DESKTOP = Path(__file__).resolve().parent.parent / "desktop"
SOURCES = DESKTOP / "build" / "logo"
INK = (18, 17, 23)
# The website's master sits over the ink with its light's coverage raised 7.75 times and its colour
# eased (gamma 0.9): fitted to the website's 256 px icon, 6 of 255 apart on average.
COVERAGE = 7.75
GAMMA = 0.9
# The tile's corner: the website's icon rounds 50 of its 256 px.
CORNER = 50 / 256
# Apple's grid: a Mac icon's tile is 824 of its 1024 px.
MAC_TILE = 824 / 1024


def _source(name: str) -> Image.Image:
    return Image.open(SOURCES / name).convert("RGBA")


def _master(size: int) -> Image.Image:
    rays = _source("seam-rays-1280.webp").resize((size, size), Image.Resampling.LANCZOS)
    light, coverage = rays.convert("RGB"), rays.getchannel("A")
    light = light.point([round(255 * (v / 255) ** GAMMA) for v in range(256)] * 3)
    coverage = coverage.point([min(255, round(v * COVERAGE)) for v in range(256)])
    tile = Image.new("RGB", (size, size), INK)
    tile.paste(light, (0, 0), coverage)
    return tile


def _corners(tile: Image.Image) -> Image.Image:
    size = tile.width
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size * 4 - 1, size * 4 - 1), round(size * 4 * CORNER), fill=255
    )
    out = tile.convert("RGBA")
    out.putalpha(mask.resize((size, size), Image.Resampling.LANCZOS))
    return out


def tile(size: int) -> Image.Image:
    """The tile, `size` px square, from the nearest source at or above that size."""
    if size in (16, 32):
        return _source(f"seam-{size}.png")
    if size <= 256:
        return _source("seam-256.png").resize((size, size), Image.Resampling.LANCZOS)
    return _corners(_master(size))


def placed(size: int, inner: int) -> Image.Image:
    """The tile `inner` px square, centred in a clear `size` px square."""
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    offset = (size - inner) // 2
    out.alpha_composite(tile(inner), (offset, offset))
    return out


def mac(size: int) -> Image.Image:
    return placed(size, round(size * MAC_TILE))


def png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def icns(entries: list[tuple[str, Image.Image]]) -> bytes:
    """A Mac .icns of PNG entries, which macOS reads from 10.7 on; no iconutil needed."""
    body = b"".join(
        kind.encode() + struct.pack(">I", len(data) + 8) + data
        for kind, data in ((kind, png(image)) for kind, image in entries)
    )
    return b"icns" + struct.pack(">I", len(body) + 8) + body


# The drawn wordmark "Atlas" from the brand kit's small lockup: its baseline at y 0, 203 wide, its
# capitals 73.5 tall.
WORDMARK = (Path(__file__).resolve().parent / "atlas-wordmark.path").read_text().strip()


def _embedded(size: int) -> str:
    return "data:image/png;base64," + base64.b64encode(png(tile(size))).decode()


def mark_svg() -> bytes:
    """The tile alone, drawn at 20 to 40 px, so 128 px covers a 3x screen."""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100" height="100">'
        f'<image href="{_embedded(128)}" width="100" height="100"/></svg>\n'
    ).encode()


def lockup_svg(fill: str = "#121117") -> bytes:
    """The tile, then "Atlas" in ink (or paper on dark), centred on it."""
    scale = 46 / 73.5
    x = 80 + 22
    width = int(x + 203 * scale + 3)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} 100" width="{width}" '
        f'height="100"><image href="{_embedded(128)}" x="0" y="10" width="80" height="80"/>'
        f'<path transform="translate({x} 73) scale({scale:.4f})" d="{WORDMARK}" fill="{fill}"/>'
        "</svg>\n"
    ).encode()


LOGO_FILES: dict[str, Callable[[], bytes]] = {
    "build/icon.icns": lambda: icns(
        [
            ("icp4", mac(16)),
            ("icp5", mac(32)),
            ("icp6", mac(64)),
            ("ic07", mac(128)),
            ("ic08", mac(256)),
            ("ic09", mac(512)),
            ("ic10", mac(1024)),
            ("ic11", mac(32)),
            ("ic12", mac(64)),
            ("ic13", mac(256)),
            ("ic14", mac(512)),
        ]
    ),
    "build/icon.png": lambda: png(mac(1024)),
    "src/renderer/assets/brand/app-icon.png": lambda: png(mac(1024)),
    # A menu-bar extra sits in 22 pt; the tile is the website's own 16 and 32 px icon.
    "resources/trayIcon.png": lambda: png(placed(22, 16)),
    "resources/trayIcon@2x.png": lambda: png(placed(44, 32)),
    "resources/trayIconWin.png": lambda: png(tile(16)),
    "resources/trayIconWin@2x.png": lambda: png(tile(32)),
    "src/renderer/assets/brand/mark-small-light.svg": mark_svg,
    "src/renderer/assets/brand/lockup-small-light.svg": lockup_svg,
    "src/renderer/assets/brand/lockup-small-dark.svg": lambda: lockup_svg("#edebf0"),
}


def main() -> None:
    manifest_path = DESKTOP / "scripts" / "brand-kit.json"
    manifest = json.loads(manifest_path.read_text())
    for file, draw in LOGO_FILES.items():
        data = draw()
        (DESKTOP / file).write_bytes(data)
        manifest["files"].pop(file, None)
        manifest["own"][file] = {
            "made": "scripts/make_app_icon.py",
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        print(f"{file}: {len(data)} bytes")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
