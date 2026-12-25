"""Only an unambiguous label and value may narrow a local read-only image."""

import asyncio
import base64
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from atlas import ocr_models
from atlas.harness import window_field
from atlas.harness.window_field import Line, region
from atlas.pictures import Picture
from atlas.store.sessions import Message

TITLE = Line("Exchange", 10, 5, 70, 9)
LABEL = Line("Parcel number", 30, 52, 120, 10)
VALUE = Line("BX202", 31, 74, 64, 13)
QUESTION = "What is the parcel number on my screen?"


def test_one_adjacent_value_keeps_the_complete_pair() -> None:
    box = region(QUESTION, [TITLE, LABEL, VALUE], 250, 200)
    assert box
    x, y, right, bottom = box
    assert 0 <= x <= 0.12 and 0.07 < y < 0.26
    assert 0.60 <= right <= 1 and 0.435 <= bottom <= 1


@pytest.mark.parametrize(
    "rows",
    [
        [TITLE, LABEL],
        [LABEL, LABEL, VALUE],
        [TITLE, LABEL, VALUE, Line("Second field", 160, 52, 70, 10)],
        [TITLE, LABEL, VALUE, Line("Extra", 38, 88, 45, 9)],
        [LABEL, Line("far away", 35, 160, 53, 9)],
        [Line("number", 30, 52, 120, 10), VALUE],
        [Line("Parcel number", 30, 5, 120, 10), Line("Other", 31, 27, 64, 13)],
    ],
)
def test_ambiguous_layout_keeps_the_whole_window(rows: list[Line]) -> None:
    assert region(QUESTION, rows, 250, 200) is None


def test_unavailable_ocr_and_bad_input_keep_original(monkeypatch: pytest.MonkeyPatch) -> None:
    first = Message("user", QUESTION, pictures=(Picture("image/jpeg", "bad data"),))
    monkeypatch.setattr(ocr_models, "local_tessdata_dir", lambda: None)
    original, marker = asyncio.run(window_field.detail(first))
    assert original is first and marker is None
    monkeypatch.setattr(ocr_models, "local_tessdata_dir", lambda: Path("."))
    original, marker = asyncio.run(window_field.detail(first))
    assert original is first and marker is None


def test_window_detail_keeps_coordinates_and_rejects_padding() -> None:
    import io

    from PIL import Image

    from atlas.pictures import window_region

    source = io.BytesIO()
    Image.new("RGB", (100, 80), "white").save(source, "PNG")
    png = source.getvalue()
    with pytest.raises(ValueError, match="Invalid window region"):
        window_region(png, (-0.1, 0, 1, 1))
    with pytest.raises(ValueError, match="Empty window region"):
        window_region(png, (0, 0, 0.001, 1))
    detail = window_region(png, (0.25, 0.125, 0.75, 0.5))
    with Image.open(io.BytesIO(detail)) as image:
        assert image.size == (50, 30)


def test_the_parser_process_gets_the_language_folder_and_none_of_the_engines_keys(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "a-key")
    monkeypatch.setenv("ATLAS_VAULT_KEY", "a-vault-key")
    monkeypatch.setattr(ocr_models, "local_tessdata_dir", lambda: tmp_path)
    started: list[tuple[object, ...]] = []
    seen: list[dict[str, str]] = []
    start = asyncio.create_subprocess_exec
    tell = "import json, os, sys; sys.stdin.read(); print(json.dumps(dict(os.environ)))"

    async def spy(*command: str, **options: Any) -> asyncio.subprocess.Process:
        started.append(command)
        return await start(sys.executable, "-c", tell, **options)

    def decoded(message: Message, output: bytes, code: int | None) -> tuple[Message, None]:
        assert code == 0
        seen.append(json.loads(output))
        return message, None

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    monkeypatch.setattr(window_field, "_decoded", decoded)
    picture = Picture("image/png", base64.b64encode(b"picture").decode())
    asyncio.run(window_field.detail(Message("user", QUESTION, pictures=(picture,))))

    assert started == [(sys.executable, "-P", "-m", "atlas.harness.window_field", str(tmp_path))]
    [environment] = seen
    assert environment["PATH"]
    assert not {"OPENAI_API_KEY", "ATLAS_VAULT_KEY", "ATLAS_HOME"} & set(environment)


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Password", True),
        ("Your verification code", True),
        ("API key", True),
        ("Backup codes", True),
        ("Sign in", False),
        ("Security", False),
        ("Login history", False),
        ("Pin this tab", False),
    ],
)
def test_only_a_page_that_shows_a_credential_is_withheld(text: str, shown: bool) -> None:
    lines = [LABEL, VALUE, Line(text, 20, 150, 120, 12)]
    assert window_field._shows_a_credential(lines) is shown  # pyright: ignore[reportPrivateUsage] - the rule itself is what is tested
    # Either way it is never narrowed to one field.
    assert region(QUESTION, lines, 250, 200) is None
