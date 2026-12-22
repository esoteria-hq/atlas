"""What a change to a drawn picture moved, measured part by part."""

import base64
import io

import pytest
from PIL import Image, ImageDraw

from atlas import pictures
from atlas.tools.picture_changes import Parts, moved

# Twelve by eight cells: a field below, a boy standing in it, his shirt on him.
FIELD, BOY, SHIRT = 1, 2, 3
_ROWS = [
    [0] * 12,
    [0] * 5 + [BOY] * 2 + [0] * 5,
    [0] * 4 + [SHIRT] * 4 + [0] * 4,
    [0] * 4 + [SHIRT] * 4 + [0] * 4,
    [FIELD] * 5 + [BOY] * 2 + [FIELD] * 5,
    *[[FIELD] * 12] * 3,
]
PARTS = Parts(
    ("field", "boy", "T-shirt"), 12, 8, [n for row in _ROWS for cell in row for n in (cell, 1)]
)


def _picture(shirt: str = "blue", field: str = "green", boy_at: int = 500) -> bytes:
    picture = Image.new("RGB", (1200, 800), "lightblue")
    pen = ImageDraw.Draw(picture)
    pen.rectangle((0, 400, 1200, 800), fill=field)
    pen.rectangle((boy_at, 100, boy_at + 200, 500), fill="tan")
    pen.rectangle((boy_at - 100, 200, boy_at + 300, 400), fill=shirt)
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def _moved(after: bytes) -> dict[str, int]:
    return moved(_picture(), base64.b64encode(after).decode(), PARTS)


def test_the_same_picture_moved_nothing() -> None:
    assert _moved(_picture()) == {}


def test_a_new_colour_is_that_part_alone() -> None:
    assert _moved(_picture(shirt="red")) == {"T-shirt": 100}
    assert _moved(_picture(shirt="red", field="purple")) == {"field": 100, "T-shirt": 100}


def test_a_part_that_slid_shows_on_everything_it_touched() -> None:
    slid = _moved(_picture(boy_at=600))
    assert set(slid) == {"the rest", "field", "boy", "T-shirt"}
    assert 0 < slid["field"] < 20


def test_a_picture_kept_as_a_jpeg_has_not_moved() -> None:
    kept = io.BytesIO()
    Image.open(io.BytesIO(_picture())).save(kept, "JPEG", quality=94)
    assert _moved(kept.getvalue()) == {}


def test_a_picture_that_cannot_be_opened_raises() -> None:
    with pytest.raises(pictures.Unreadable):
        _moved(b"not a picture")
