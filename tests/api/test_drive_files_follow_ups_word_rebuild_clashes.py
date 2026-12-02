"""A weekly rebuild of a Word file in OneDrive refuses when Atlas and the user changed the same
line, and keeps a user's edit it can't carry private in Atlas rather than dropping it."""

import io
from zipfile import ZipFile

import docx
import pytest
from fastapi.testclient import TestClient

from tests.api.drive_placing_cases import rendered_pages
from tests.api.drive_word_follow_up_cases import REPORT, office_files, weekly_routine, weekly_run
from tests.api.rpc import Rpc
from tests.fakes.documents import docx_with
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.usefixtures("pages_look_fine")


def test_a_weekly_rebuild_refuses_when_both_atlas_and_the_user_changed_the_same_line(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rendered_pages(monkeypatch)
    routine_id = weekly_routine(rpc, browser, fake_microsoft)
    first = weekly_run(fake_openai, rpc, routine_id, ["Revenue: 10", "Notes"])
    assert office_files(fake_microsoft), first.get("verification")
    [placed] = office_files(fake_microsoft)
    placed.content = theirs = docx_with("Notes")

    second = weekly_run(fake_openai, rpc, routine_id, ["Revenue: 12", "Notes"])

    assert "file" in second, second
    assert office_files(fake_microsoft) == [placed]
    assert placed.content == theirs
    assert "couldn't safely carry" in second["drive_message"]

    third = weekly_run(fake_openai, rpc, routine_id, ["Revenue: 14", "Notes"])
    assert "couldn't safely carry" in third["drive_message"]
    assert office_files(fake_microsoft) == [placed]
    assert placed.content == theirs


@pytest.mark.parametrize("changed", ["table", "picture", "unreadable"])
def test_a_weekly_rebuild_keeps_unsupported_user_edits_private_in_atlas(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    monkeypatch: pytest.MonkeyPatch,
    changed: str,
) -> None:
    import base64

    from PIL import Image

    rendered_pages(monkeypatch)
    routine_id = weekly_routine(rpc, browser, fake_microsoft)
    picture = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(picture, format="PNG")
    blocks = [*REPORT, {"kind": "image", "image": base64.b64encode(picture.getvalue()).decode()}]
    weekly_run(fake_openai, rpc, routine_id, blocks)
    [placed] = office_files(fake_microsoft)
    edited = docx.Document(io.BytesIO(placed.content))
    if changed == "table":
        edited.tables[0].cell(1, 1).text = "My revised forecast"
    elif changed == "picture":
        picture = io.BytesIO()
        Image.new("RGB", (20, 20), "blue").save(picture, format="PNG")
    out = io.BytesIO()
    edited.save(out)
    if changed == "picture":
        rewritten = io.BytesIO()
        with ZipFile(io.BytesIO(out.getvalue())) as before, ZipFile(rewritten, "w") as after:
            for entry in before.infolist():
                content = (
                    picture.getvalue()
                    if entry.filename.startswith("word/media/")
                    else before.read(entry)
                )
                after.writestr(entry, content)
        out = rewritten
    placed.content = theirs = (
        b"not a readable Word document" if changed == "unreadable" else out.getvalue()
    )

    second = weekly_run(fake_openai, rpc, routine_id, blocks)

    assert "file" in second, second
    assert office_files(fake_microsoft) == [placed]
    assert placed.content == theirs
    assert "stays in Atlas" in second["drive_message"]
