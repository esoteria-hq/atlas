"""An isolated field may confirm spacing. No recognised text is passed to the model."""

import asyncio
from dataclasses import replace

import pytest

from atlas.harness import window_field, window_read
from atlas.harness.openai_stream_events import ModelReply, TextDelta
from atlas.harness.window_field import Line, region

TITLE = Line("Workspace", 10, 4, 80, 9)
LABEL = Line("Parcel identifier", 30, 52, 120, 10)
VALUE = Line("TS-419", 31, 74, 51, 13)
QUESTION = "What is the parcel identifier in this window?"
RIGHT = Line("TS-419", 170, 52, 51, 12)
PIECES = [Line("Parcel", 30, 52, 45, 10), Line("identifier", 81, 52, 69, 10)]


@pytest.mark.parametrize("label", [[LABEL], PIECES])
@pytest.mark.parametrize("value", [VALUE, RIGHT])
def test_field_preserves_label_and_adjacent_value(label: list[Line], value: Line) -> None:
    box = region(QUESTION, [TITLE, *label, value], 320, 200)
    assert box
    x, y, end, bottom = box
    assert x * 320 <= 30 and y * 200 <= 52
    assert end * 320 >= value.x + value.width and bottom * 200 >= value.y + value.height


@pytest.mark.parametrize(
    "rows",
    [
        [LABEL, RIGHT, VALUE],
        [LABEL, replace(RIGHT, text="Edit")],
        [LABEL, RIGHT, Line("Second", 180, 70, 67, 10)],
        [LABEL, RIGHT, replace(RIGHT, x=235)],
        [LABEL, RIGHT, replace(LABEL, y=112)],
        [*PIECES, RIGHT, replace(LABEL, y=112)],
        [LABEL, replace(RIGHT, x=254)],
        [LABEL, replace(RIGHT, x=134)],
        [LABEL, replace(RIGHT, y=64)],
        [LABEL, replace(RIGHT, height=0)],
        [LABEL, replace(RIGHT, width=-1)],
        [LABEL, replace(RIGHT, text="identifier")],
        [LABEL, replace(RIGHT, text="Read icon")],
        [LABEL, replace(RIGHT, text="")],
        [LABEL, RIGHT, Line("Sign-in", 20, 134, 52, 13)],
        [LABEL, RIGHT, Line("Verification code", 20, 134, 122, 13)],
        [LABEL, RIGHT, Line("Password", 20, 134, 85, 13)],
        [LABEL, RIGHT, Line("API key", 20, 134, 85, 13)],
        [LABEL, RIGHT, Line("Recovery code", 20, 134, 85, 13)],
    ],
)
def test_never_narrow_ambiguous_or_sensitive_rows(rows: list[Line]) -> None:
    assert region(QUESTION, [TITLE, *rows], 320, 200) is None


@pytest.mark.parametrize(
    ("ocr", "answer", "expected"),
    [
        ("TS-419", "TS - 419", "TS-419"),
        ("QD-30F", "QD - 30F", "QD-30F"),
        ("QU2-206", "QU2 - 206", "QU2-206"),
        ("TS-419", "TS- 419", "TS-419"),
        ("TS-419", "TS -419", "TS-419"),
        ("TS - 419", "TS - 419", "TS - 419"),
        ("TS-418", "TS - 419", "TS - 419"),
        ("ts-419", "TS - 419", "TS - 419"),
        ("TS-419", "TS − 419", "TS − 419"),
        ("TS-419", "Maybe TS - 419", "Maybe TS - 419"),
        ("TS-419", "TS - 419.", "TS - 419."),
        ("TS-419", "TS-419", "TS-419"),
        ("TS-419", "TS - 419\nTA - 422", "TS - 419\nTA - 422"),
        ("20-10", "20 - 10", "20 - 10"),
        ("A-1", "A - 1", "A - 1"),
        ("TS-419", "TS\t- 419", "TS\t- 419"),
        ("TS-419", "TS\u00a0- 419", "TS\u00a0- 419"),
        ("Open-Sheet", "Open - Sheet", "Open - Sheet"),
        ("", "TS - 419", "TS - 419"),
        ("TS-419", "TC - 419", "TC - 419"),
    ],
)
def test_exact_observed_identifier_only(ocr: str, answer: str, expected: str) -> None:
    marker = window_field.identifier(ocr)

    async def stream():
        yield TextDelta("This partial is never for display")
        yield ModelReply("local", f"[to type]\n{answer}")

    async def collect():
        return [event async for event in window_read.answer(stream(), marker)]

    delta, final = asyncio.run(collect())
    assert isinstance(delta, TextDelta) and isinstance(final, ModelReply)
    assert delta.text == final.text == f"[to read]\n{expected}"
    assert not final.tool_calls


def test_another_column_must_stay_entirely_outside_the_padded_region() -> None:
    other = [Line("Alternate route", 250, 52, 83, 10), Line("ZD-19B", 250, 74, 54, 13)]
    box = region(QUESTION, [TITLE, LABEL, VALUE, *other], 360, 200)
    assert box and box[2] * 360 < 250
    assert (
        region(QUESTION, [TITLE, LABEL, VALUE, *other, Line("Edit", 175, 60, 35, 10)], 360, 200)
        is None
    )


def test_interrupted_scan_withdraws_only_the_pending_picture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from collections import OrderedDict

    from atlas.harness import sent_pictures
    from atlas.harness.openai_transport import ModelRequest
    from atlas.model_providers import ServerModel
    from atlas.pictures import Picture
    from atlas.store.sessions import Message

    async def interrupt(message: Message) -> tuple[Message | None, bytes | None]:
        raise asyncio.CancelledError()

    monkeypatch.setattr(window_field, "detail", interrupt)
    monkeypatch.setattr(sent_pictures, "_kept", OrderedDict[str, dict[int, tuple[Picture, ...]]]())
    previous = Picture("image/jpeg", "same")
    current = Picture("image/jpeg", "same")
    sent_pictures.remember("scanning", 1, [previous])
    sent_pictures.remember("scanning", 2, [current])
    message = Message("user", QUESTION, pictures=(current,))
    request = ModelRequest(
        "", [message], "medium", 512, cache_scope="scanning", runs_own=True, window_question=True
    )
    server = ServerModel("http://127.0.0.1:11434/v1", window=131072, acts=True, sees=True)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(window_read.for_server(request, server))
    assert sent_pictures.of("scanning")[1][0] is previous
    assert not sent_pictures.of("scanning")[2]
