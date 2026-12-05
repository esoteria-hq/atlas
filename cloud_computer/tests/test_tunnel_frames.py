"""The tunnel frames against tunnel_frames.json, the examples the desktop codec must pass too."""

import json
from pathlib import Path
from typing import Any, cast

import pytest

from cloud_computer import tunnel_frames as frames

EXAMPLES: dict[str, Any] = json.loads((Path(__file__).parent / "tunnel_frames.json").read_text())
_TWINS = (
    "change tunnel_frames.py and desktop/src/main/mac-route/frames.ts together, and"
    " tests/tunnel_frames.json with them: both sides pass that file"
)


def _bytes(value: Any) -> bytes:
    if isinstance(value, list):
        return b"".join(_bytes(part) for part in cast(list[Any], value))
    if isinstance(value, dict):
        repeated = cast(dict[str, Any], value)
        return _bytes(repeated["repeat"]) * repeated["times"]
    return bytes.fromhex(value)


def _frame(fields: dict[str, Any]) -> frames.Frame:
    match fields["type"]:
        case "open":
            return frames.Open(fields["stream"], fields["host"], fields["port"])
        case "opened":
            return frames.Opened(fields["stream"])
        case "data":
            return frames.Data(fields["stream"], _bytes(fields["data"]))
        case "close":
            return frames.Close(fields["stream"])
        case "error":
            return frames.Error(fields["stream"], fields["reason"])
        case "credit":
            return frames.Credit(fields["stream"], fields["bytes"])
        case "ping":
            return frames.Ping(fields["nonce"])
        case "pong":
            return frames.Pong(fields["nonce"])
        case other:
            raise AssertionError(f"no such frame type in the examples: {other}")


def _named(section: str) -> list[Any]:
    return [pytest.param(example, id=example["name"]) for example in EXAMPLES[section]]


def test_the_examples_cover_every_frame_type_and_reason() -> None:
    types = {example["frame"]["type"] for example in EXAMPLES["frames"]}
    reasons = {
        example["frame"]["reason"]
        for example in EXAMPLES["frames"]
        if example["frame"]["type"] == "error"
    }
    assert types == {"open", "opened", "data", "close", "error", "credit", "ping", "pong"}, _TWINS
    assert reasons == set(frames.REASONS), _TWINS


@pytest.mark.parametrize("example", _named("frames"))
def test_a_frame_encodes_to_its_example_bytes(example: dict[str, Any]) -> None:
    assert frames.encode(_frame(example["frame"])) == _bytes(example["hex"]), _TWINS


@pytest.mark.parametrize("example", _named("frames"))
def test_example_bytes_decode_to_their_frame(example: dict[str, Any]) -> None:
    assert frames.decode(_bytes(example["hex"])) == _frame(example["frame"]), _TWINS


@pytest.mark.parametrize("example", _named("refused"))
def test_a_bad_frame_is_refused(example: dict[str, Any]) -> None:
    with pytest.raises(frames.FrameRefused):
        frames.decode(_bytes(example["hex"]))


@pytest.mark.parametrize("example", _named("unencodable"))
def test_a_frame_the_format_cannot_carry_is_not_encoded(example: dict[str, Any]) -> None:
    with pytest.raises(frames.FrameRefused):
        frames.encode(_frame(example["frame"]))
