"""Pictures in a Canvas: `canvas_image` copies one into the Canvas's own store, by its bytes'
kind and within its limits, and the Canvas shows it as `asset:<name>`, carried inside its page."""

import base64
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.tools.registry import JsonObject
from tests.api.rpc import Rpc
from tests.api.test_ws_canvases import PIPELINE
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node")

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


def _canvas(fake_openai: FakeOpenAI, rpc: Rpc) -> JsonObject:
    return run_tool(fake_openai, rpc, "canvas_write", {"contents": PIPELINE}).result


def _image(fake_openai: FakeOpenAI, rpc: Rpc, args: JsonObject) -> JsonObject:
    return run_tool(fake_openai, rpc, "SaveCanvasImage", args).result


def test_a_picture_goes_into_the_canvas_and_its_reference_shows_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    written = _canvas(fake_openai, rpc)
    data = base64.b64encode(PNG).decode()

    kept = _image(
        fake_openai, rpc, {"canvas_id": written["canvas_id"], "data": data, "name": "chart"}
    )

    assert kept["src"] == "asset:chart", kept
    shown = rpc.call("canvas.get", {"file_id": written["file"]["id"]})["canvas"]
    [image] = shown["images"]
    assert (image["name"], image["media_type"]) == ("chart", "image/png")
    got = rpc.call("canvas.image", {"canvas_id": written["canvas_id"], "name": "chart"})
    assert base64.b64decode(got["data"]) == PNG and got["media_type"] == "image/png"


@pytest.mark.parametrize(
    ("data", "said"),
    [
        (base64.b64encode(b"not a picture at all").decode(), "PNG, JPEG, WebP or GIF"),
        (base64.b64encode(PNG + b"\0" * (1024 * 1024)).decode(), "1 MB"),
        ("%%%", "base64"),
    ],
    ids=["text", "over-a-megabyte", "not-base64"],
)
def test_bytes_that_are_not_a_small_enough_picture_are_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, data: str, said: str
) -> None:
    written = _canvas(fake_openai, rpc)

    refused = _image(fake_openai, rpc, {"canvas_id": written["canvas_id"], "data": data})

    assert said in refused["error"], refused
    shown = rpc.call("canvas.get", {"file_id": written["file"]["id"]})["canvas"]
    assert shown["images"] == []


def test_a_canvas_holds_at_most_twenty_pictures(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    written = _canvas(fake_openai, rpc)
    data = base64.b64encode(PNG).decode()
    for n in range(20):
        run_tool(
            fake_openai,
            rpc,
            "SaveCanvasImage",
            {"canvas_id": written["canvas_id"], "data": data, "name": f"p{n}"},
        )

    refused = _image(
        fake_openai, rpc, {"canvas_id": written["canvas_id"], "data": data, "name": "p20"}
    )
    replaced = _image(
        fake_openai, rpc, {"canvas_id": written["canvas_id"], "data": data, "name": "p3"}
    )

    assert "20" in refused["error"], refused
    assert replaced["src"] == "asset:p3"


def test_a_canvas_holds_at_most_eight_megabytes_of_pictures_in_all(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.tools import canvas_images

    monkeypatch.setattr(canvas_images, "MOST_TOTAL_BYTES", 2 * len(PNG) + 10)
    written = _canvas(fake_openai, rpc)
    data = base64.b64encode(PNG).decode()
    for name in ("a", "b"):
        _image(fake_openai, rpc, {"canvas_id": written["canvas_id"], "data": data, "name": name})

    refused = _image(
        fake_openai, rpc, {"canvas_id": written["canvas_id"], "data": data, "name": "c"}
    )
    replaced = _image(
        fake_openai, rpc, {"canvas_id": written["canvas_id"], "data": data, "name": "b"}
    )

    assert "8 MB" in refused["error"], refused
    assert replaced["src"] == "asset:b"


def test_a_canvas_s_page_carries_its_pictures_inline(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = tmp_path / "runtime.js"
    runtime.write_text("window.AtlasCanvas = { mount() {} };")
    monkeypatch.setattr(paths, "canvas_runtime", lambda: runtime)
    written = _canvas(fake_openai, rpc)
    data = base64.b64encode(PNG).decode()
    _image(fake_openai, rpc, {"canvas_id": written["canvas_id"], "data": data, "name": "chart"})

    drawn = client.get(f"/canvases/{written['file']['id']}")

    assert f'"chart":"data:image/png;base64,{data}"' in drawn.text


def test_saving_an_image_to_a_missing_canvas_names_write_canvas(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    data = base64.b64encode(PNG).decode()
    refused = _image(fake_openai, rpc, {"canvas_id": "missing", "data": data, "name": "chart"})

    assert "WriteCanvas" in refused["error"]
    assert "canvas_write" not in refused["error"]
