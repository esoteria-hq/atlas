"""The Screen's page messages against page_screen_frames.json, the examples the desktop codec
must pass too."""

import json
from pathlib import Path
from typing import Any, cast

import pytest

from cloud_computer import page_screen_frames as frames

EXAMPLES: dict[str, Any] = json.loads(
    (Path(__file__).parent / "page_screen_frames.json").read_text()
)
_TWINS = (
    "change page_screen_frames.py and desktop/src/renderer/app/screen/page-frames.ts together,"
    " and tests/page_screen_frames.json with them: both sides pass that file"
)
_TO_VIEWER = {
    "frame",
    "status",
    "copied",
    "page",
    "go_refused",
    "tabs",
    "dialog",
    "crisp_frame",
    "cursor",
    "file_chooser",
    "downloads",
    "download_data",
    "media",
}


def _bytes(value: Any) -> bytes:
    if isinstance(value, list):
        return b"".join(_bytes(part) for part in cast(list[Any], value))
    if isinstance(value, dict):
        repeated = cast(dict[str, Any], value)
        return _bytes(repeated["repeat"]) * repeated["times"]
    return bytes.fromhex(value)


def _message(fields: dict[str, Any]) -> frames.ToViewer | frames.FromViewer:
    match fields["type"]:
        case "frame":
            return frames.PageFrame(fields["seq"], _bytes(fields["jpeg"]))
        case "status":
            return frames.Status(fields["chrome"], fields["window"])
        case "copied":
            return frames.Copied(fields["text"])
        case "page":
            return frames.PageShown(
                fields["url"], fields["title"], fields["back"], fields["forward"]
            )
        case "go_refused":
            return frames.GoRefused(fields["url"])
        case "view":
            return frames.View(fields["width"], fields["height"], fields["scale"], fields["keys"])
        case "pointer":
            return frames.Pointer(
                fields["seq"],
                fields["x"],
                fields["y"],
                fields["action"],
                fields["button"],
                fields["clicks"],
                fields["modifiers"],
                fields["dx"],
                fields["dy"],
            )
        case "key":
            return frames.Key(
                fields["action"],
                fields["key"],
                fields["code"],
                fields["keyCode"],
                fields["modifiers"],
                fields["repeat"],
                fields["location"],
            )
        case "text":
            return frames.Text(fields["text"])
        case "copy":
            return frames.Copy(fields["cut"])
        case "nav":
            return frames.Nav(fields["action"], fields["url"])
        case "tabs":
            return frames.TabsShown(
                [
                    frames.TabItem(each["id"], each["url"], each["title"], each["active"])
                    for each in fields["tabs"]
                ]
            )
        case "dialog":
            return frames.DialogShown(
                fields["kind"], fields["message"], fields["defaultText"], fields["open"]
            )
        case "crisp_frame":
            return frames.CrispFrame(fields["seq"], _bytes(fields["png"]))
        case "cursor":
            return frames.CursorShown(fields["cursor"])
        case "file_chooser":
            return frames.FileChooserShown(fields["multiple"], fields["open"])
        case "downloads":
            return frames.DownloadsShown(
                [
                    frames.DownloadItem(
                        each["id"], each["name"], each["state"], each["received"], each["total"]
                    )
                    for each in fields["downloads"]
                ]
            )
        case "download_data":
            return frames.DownloadData(fields["id"], fields["name"], _bytes(fields["data"]))
        case "file_upload":
            return frames.FileUpload(fields["name"], _bytes(fields["data"]))
        case "download_get":
            return frames.DownloadRequest(fields["id"])
        case "media":
            return frames.MediaShown(fields["hasMedia"], fields["playing"], fields["muted"])
        case "media_action":
            return frames.MediaAction(fields["action"])
        case "tab":
            return frames.TabAction(fields["action"], fields["tabId"], fields["url"])
        case "dialog_answer":
            return frames.DialogAnswer(fields["accept"], fields["text"])
        case "find":
            return frames.FindInPage(fields["query"], fields["forward"])
        case "zoom":
            return frames.ZoomPage(fields["level"])
        case other:
            raise AssertionError(f"no such message type in the examples: {other}")


def _decoder(way: str) -> Any:
    return frames.decode_to_viewer if way == "to_viewer" else frames.decode_from_viewer


def _named(section: str) -> list[Any]:
    return [pytest.param(example, id=example["name"]) for example in EXAMPLES[section]]


def test_the_examples_cover_every_kind() -> None:
    types = {example["message"]["type"] for example in EXAMPLES["messages"]}
    assert types == {
        "frame",
        "status",
        "copied",
        "page",
        "go_refused",
        "view",
        "pointer",
        "key",
        "text",
        "copy",
        "nav",
        "tabs",
        "dialog",
        "crisp_frame",
        "cursor",
        "file_chooser",
        "downloads",
        "download_data",
        "tab",
        "dialog_answer",
        "find",
        "zoom",
        "file_upload",
        "download_get",
        "media",
        "media_action",
    }, _TWINS


@pytest.mark.parametrize("example", _named("messages"))
def test_a_message_encodes_to_its_example_bytes(example: dict[str, Any]) -> None:
    assert frames.encode(_message(example["message"])) == _bytes(example["hex"]), _TWINS


@pytest.mark.parametrize("example", _named("messages"))
def test_example_bytes_decode_to_their_message_on_their_way(example: dict[str, Any]) -> None:
    fields = example["message"]
    way = "to_viewer" if fields["type"] in _TO_VIEWER else "from_viewer"
    assert _decoder(way)(_bytes(example["hex"])) == _message(fields), _TWINS


@pytest.mark.parametrize("example", _named("decoded"))
def test_older_bytes_decode_to_their_message_on_their_way(example: dict[str, Any]) -> None:
    assert _decoder(example["way"])(_bytes(example["hex"])) == _message(example["message"]), _TWINS


@pytest.mark.parametrize("example", _named("skipped"))
def test_a_kind_this_side_doesnt_know_is_skipped(example: dict[str, Any]) -> None:
    assert _decoder(example["way"])(_bytes(example["hex"])) is None


@pytest.mark.parametrize("example", _named("refused"))
def test_a_bad_message_is_refused(example: dict[str, Any]) -> None:
    with pytest.raises(frames.FrameRefused):
        _decoder(example["way"])(_bytes(example["hex"]))


@pytest.mark.parametrize("example", _named("unencodable"))
def test_a_message_the_layout_cannot_carry_is_not_encoded(example: dict[str, Any]) -> None:
    with pytest.raises(frames.FrameRefused):
        frames.encode(_message(example["message"]))


def test_text_past_max_text_is_not_encoded() -> None:
    frames.encode(frames.Text("a" * frames.MAX_TEXT))
    with pytest.raises(frames.FrameRefused):
        frames.encode(frames.Text("a" * (frames.MAX_TEXT + 1)))


def test_max_text_counts_utf16_units_as_the_desktop_does() -> None:
    frames.encode(frames.Text("😀" * (frames.MAX_TEXT // 2)))
    with pytest.raises(frames.FrameRefused):
        frames.encode(frames.Text("😀" * (frames.MAX_TEXT // 2) + "a"))
