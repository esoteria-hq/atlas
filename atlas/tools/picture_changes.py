"""What a change to a drawn picture moved, part by part: the picture the user has beside the one
just drawn, so a change to a T-shirt that also moved the face is caught by measuring, not by eye."""

import base64
import io
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image, ImageChops

# A pixel moved when its colour did by more than this in any channel, of 255: more than a JPEG's
# noise, less than a shade a person would notice.
_MOVED = 20
# A cell of the parts' grid moved when this share of its pixels did.
_CELL_MOVED = 0.2
_PIXELS_TO_A_CELL = 6
ELSEWHERE = "the rest"


@dataclass(frozen=True)
class Parts:
    """A picture's named parts on their grid (`contracts.drawn_pictures.PictureParts`)."""

    names: Sequence[str]
    columns: int
    rows: int
    runs: Sequence[int]

    def cells(self) -> list[int]:
        """Each cell's part, row by row: its place in `names` counted from one, or 0."""
        pairs = zip(self.runs[::2], self.runs[1::2], strict=False)
        return [part for part, count in pairs for _ in range(count)]


def moved(before: bytes, after: str, parts: Parts) -> dict[str, int]:
    """How much of each part of the new picture (base64) differs from the user's, in percent; parts
    that are the same are left out. Raises OSError for a picture that can't be opened."""
    size = (parts.columns * _PIXELS_TO_A_CELL, parts.rows * _PIXELS_TO_A_CELL)
    old, new = (_small(content, size) for content in (before, base64.b64decode(after)))
    red, green, blue = ImageChops.difference(old, new).split()
    most = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    changed = most.point([0] * (_MOVED + 1) + [255] * (255 - _MOVED))
    # Each cell's mean is the share of its pixels that moved.
    shares = changed.resize((parts.columns, parts.rows), Image.Resampling.BOX).tobytes()
    cells = parts.cells()
    whole = Counter(cells)
    touched = Counter(
        part for part, share in zip(cells, shares, strict=False) if share / 255 >= _CELL_MOVED
    )
    names = [ELSEWHERE, *parts.names]
    percent = {names[part]: round(100 * touched[part] / whole[part]) for part in sorted(touched)}
    return {name: share for name, share in percent.items() if share}


def _small(content: bytes, size: tuple[int, int]) -> Image.Image:
    with Image.open(io.BytesIO(content)) as picture:
        return picture.convert("RGB").resize(size, Image.Resampling.BOX)
