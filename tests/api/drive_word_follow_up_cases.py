"""What the follow-ups to a Word or PowerPoint file in OneDrive share
(tests/api/test_drive_files_follow_ups_word_*.py): the OneDrive fake, a file Atlas made, and the
edits the user makes to it."""

import io
import time
from typing import Any

import docx
import pptx
import pytest
from fastapi.testclient import TestClient

from atlas.document_models import DocumentSpec, Generated
from atlas.integrations import document_runtime
from tests.api.google_accounts import connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_runs import tool_output
from tests.fakes.fake_microsoft import FakeMicrosoft, OneDriveFile
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

type Json = dict[str, Any]

USER = "user@contoso.com"
PROPOSAL: Json = {"name": "Acme proposal.docx", "save_to_drive": True, "blocks": [{"text": "Hi"}]}
PITCH: Json = {"name": "Acme pitch.pptx", "save_to_drive": True, "slides": [{"title": "Why Acme"}]}


def office_files(fake_microsoft: FakeMicrosoft) -> list[OneDriveFile]:
    return [f for f in fake_microsoft.drive(USER).files if not f.folder]


def paragraphs(content: bytes) -> list[str]:
    return [p.text for p in docx.Document(io.BytesIO(content)).paragraphs]


def slide_titles(content: bytes) -> list[str]:
    deck = pptx.Presentation(io.BytesIO(content))
    return [s.shapes.title.text if s.shapes.title is not None else "" for s in deck.slides]


def user_saves_once(monkeypatch: pytest.MonkeyPatch, placed: OneDriveFile, saved: bytes) -> bytes:
    """The user saves `saved` into `placed` while Atlas makes its first edit, after it read it."""
    made = document_runtime.generate
    saves = [saved]

    async def generate(spec: DocumentSpec, source: bytes, *_: object) -> Generated:
        if saves:
            placed.content = saves.pop()
        return await made(spec, source)

    monkeypatch.setattr(document_runtime, "generate", generate)
    return saved


def weekly_run(
    fake_openai: FakeOpenAI, rpc: Rpc, routine_id: str, blocks: list[str] | list[Json], **more: Any
) -> Json:
    """One run of the weekly routine, which makes its pipeline document in OneDrive: what
    WriteDocument gave back."""
    made = {
        "name": "Weekly pipeline.docx",
        "save_to_drive": True,
        "blocks": [{"text": each} if isinstance(each, str) else each for each in blocks],
        **more,
    }
    fake_openai.reply(ToolCall("WriteDocument", made, call_id="weekly"))
    fake_openai.reply("The pipeline is updated.")
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    deadline = time.monotonic() + HANG_GUARD
    while rpc.call("execution.get", {"task_id": task_id})["card"]["task"]["status"] != "completed":
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return tool_output(fake_openai, "weekly")


def weekly_routine(rpc: Rpc, browser: TestClient, fake_microsoft: FakeMicrosoft) -> str:
    connect_microsoft(rpc, browser, fake_microsoft, USER)
    return rpc.call(
        "routine.save",
        {
            "name": "Weekly pipeline",
            "instruction": "Every Monday, update my pipeline document in my OneDrive.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]


# A weekly report with a title, a heading, a table and words Markdown would escape.
REPORT: list[Json] = [
    {"kind": "heading", "text": "Pipeline", "level": 1},
    {"text": "Acme_Corp: *hot* lead"},
    {"kind": "table", "rows": [["Account", "Stage"], ["Acme_Corp", "*hot*"]]},
    {"text": "Globex: meeting"},
]


def as_built(content: bytes) -> tuple[list[tuple[str, str]], list[list[list[str]]]]:
    """A Word file's paragraphs with their styles, and its tables' cells."""
    document = docx.Document(io.BytesIO(content))
    return (
        [((p.style.name if p.style else None) or "", p.text) for p in document.paragraphs],
        [[[cell.text for cell in row.cells] for row in table.rows] for table in document.tables],
    )
