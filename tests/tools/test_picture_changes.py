"""What a change to a drawn picture moved, measured part by part."""

import base64
import io

import pytest
from PIL import Image, ImageDraw

from atlas import pictures
from atlas.tools.picture_changes import Parts, moved

# Cells of 25 pixels: a field below, a boy standing in it, his shirt on him.
FIELD, BOY, SHIRT = 1, 2, 3
_WIDE, _HIGH, _CELL = 48, 32, 25


def _part(column: int, row: int) -> int:
    x, y = column * _CELL, row * _CELL
    if 400 <= x < 800 and 200 <= y < 400:
        return SHIRT
    if 500 <= x < 700 and 100 <= y < 500:
        return BOY
    return FIELD if y >= 400 else 0


_CELLS = [_part(column, row) for row in range(_HIGH) for column in range(_WIDE)]
PARTS = Parts(("field", "boy", "T-shirt"), _WIDE, _HIGH, [n for cell in _CELLS for n in (cell, 1)])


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
    return moved(_picture(), base64.b64encode(after).decode(), PARTS).percent


def test_the_same_picture_moved_nothing() -> None:
    assert _moved(_picture()) == {}


def test_a_new_colour_is_that_part_alone() -> None:
    assert _moved(_picture(shirt="red")) == {"T-shirt": 100}
    assert _moved(_picture(shirt="red", field="purple")) == {"field": 100, "T-shirt": 100}


def test_a_part_that_slid_shows_on_everything_it_touched() -> None:
    slid = _moved(_picture(boy_at=600))
    assert set(slid) == {"the rest", "field", "boy", "T-shirt"}
    assert 0 < slid["field"] < 20


def test_a_neighbours_edge_is_not_blamed() -> None:
    # The new field shows in the cells the boy's legs and shirt share with it.
    assert _moved(_picture(field="purple")) == {"field": 100}


def test_a_part_too_thin_to_have_an_inside_is_named_when_it_differs() -> None:
    # A string one cell wide down the sky.
    cells = [2 if column == 2 and row < 10 else 1 for row in range(20) for column in range(20)]
    parts = Parts(("sky", "string"), 20, 20, [n for cell in cells for n in (cell, 1)])

    def drawn(string: str) -> bytes:
        picture = Image.new("RGB", (400, 400), "lightblue")
        ImageDraw.Draw(picture).rectangle((40, 0, 59, 199), fill=string)
        out = io.BytesIO()
        picture.save(out, "PNG")
        return out.getvalue()

    change = moved(drawn("black"), base64.b64encode(drawn("red")).decode(), parts)
    assert (change.percent, change.thin) == ({}, ["string"])
    same = moved(drawn("black"), base64.b64encode(drawn("black")).decode(), parts)
    assert (same.percent, same.thin) == ({}, [])


def test_a_picture_kept_as_a_jpeg_has_not_moved() -> None:
    kept = io.BytesIO()
    Image.open(io.BytesIO(_picture())).save(kept, "JPEG", quality=94)
    assert _moved(kept.getvalue()) == {}


def test_a_picture_that_cannot_be_opened_raises() -> None:
    with pytest.raises(pictures.Unreadable):
        _moved(b"not a picture")
