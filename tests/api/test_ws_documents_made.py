"""Native creation returns real downloadable files without cloud execution: a PDF, a web page for
the preview, Word and slide files that can be edited; a written document says it was checked, its
checks and Office preview are kept, a Stop discards one in progress, and a worker that fails
publishes nothing."""

import asyncio
import base64
import io
import signal

import pytest
from pypdf import PdfReader

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_create_pdf_downloads_expected_words_without_cloud(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "proposal.pdf",
            "title": "Acme proposal",
            "blocks": [{"text": "The agreed annual price is 42000."}],
        },
    )
    assert "file" in called.result, called.result
    file = called.result["file"]
    content = base64.b64decode(rpc.call("artifact.read", {"id": file["id"]})["data"])
    assert (
        "The agreed annual price is 42000."
        in PdfReader(io.BytesIO(content)).pages[0].extract_text()
    )
    assert called.result["verification"]["structure"] == "passed"
    assert fake_cloud_computer.requests == []


def test_dashboard_web_page_is_kept_for_the_preview_beside_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    page = "<!doctype html><title>IPL</title><svg><rect width='40' height='12'/></svg>"
    called = run_tool(
        fake_openai, rpc, "WriteDocument", {"name": "ipl-dashboard.html", "content": page}
    )
    assert "file" in called.result, called.result
    file = rpc.call("artifact.get", {"id": called.result["file"]["id"]})["file"]
    assert file["media_type"] == "text/html"
    read = rpc.call("artifact.read", {"id": file["id"]})["data"]
    assert base64.b64decode(read).decode() == page
    assert fake_cloud_computer.requests == []


@pytest.mark.usefixtures("pages_look_fine")
def test_a_written_document_says_it_was_checked_so_atlas_does_not_check_it_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Told only "Saved ... for download.", Atlas ran CheckDocument on each file it had just
    # written, drawing and looking at its pages again (issues/49-document-check-twice.md).
    word = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "brief.docx", "blocks": [{"text": "Call goals and next steps."}]},
    )

    assert word.result["verification"]["layout"] == "passed", word.result
    assert word.result["message"] == (
        "Saved brief.docx for download. Its checks passed: its 1 page was drawn and looked at,"
        " so this is its check and CheckDocument would only repeat it."
    )


def test_create_word_and_slide_files_are_editable(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    import docx
    from pptx import Presentation

    word = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "proposal.docx", "blocks": [{"text": "Annual contract: 42000"}]},
    )
    assert "file" in word.result, word.result
    content = base64.b64decode(rpc.call("artifact.read", {"id": word.result["file"]["id"]})["data"])
    assert docx.Document(io.BytesIO(content)).paragraphs[0].text == "Annual contract: 42000"
    deck = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "proposal.pptx",
            "slides": [{"title": "Acme proposal", "body": ["Annual contract: 42000"]}],
        },
    )
    assert "file" in deck.result, deck.result
    content = base64.b64decode(rpc.call("artifact.read", {"id": deck.result["file"]["id"]})["data"])
    title = Presentation(io.BytesIO(content)).slides[0].shapes.title
    assert title is not None and title.text == "Acme proposal"


def test_checks_and_office_preview_are_retained_without_cloud(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    created = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "retained.docx", "content": "Retained preview"},
    )
    assert "file" in created.result, created.result
    file_id = created.result["file"]["id"]
    retained = rpc.call("artifact.get", {"id": file_id})["file"]
    assert retained["verification"]["content"] == "passed"
    rendered = rpc.call("artifact.preview", {"id": file_id})
    assert (
        "Retained preview"
        in PdfReader(io.BytesIO(base64.b64decode(rendered["data"]))).pages[0].extract_text()
    )
    assert fake_cloud_computer.requests == []
    rpc.call("session.delete", {"session_id": created.session_id})
    assert (
        rpc.call("artifact.get", {"id": file_id})["file"]["verification"]
        == retained["verification"]
    )


def test_stop_discards_in_progress_document(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    from tests.fakes.fake_openai import ToolCall

    fake_openai.reply(
        ToolCall(
            "WriteDocument",
            {
                "name": "stopped.pdf",
                "blocks": [{"text": "Large document " * 40} for _ in range(300)],
            },
        )
    )
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Create a large PDF"})
    event = rpc.event()
    while event["type"] != "tool.start":
        assert event["type"] != "message.complete", event
        event = rpc.event()
    rpc.call("session.interrupt", {"session_id": session})
    assert rpc.events_until_complete()[-1]["payload"]["status"] == "interrupted"
    assert rpc.call("artifact.list", {"session_id": session})["files"] == []


def test_inspection_does_not_claim_an_uncompared_content_check(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    created = run_tool(
        fake_openai, rpc, "WriteDocument", {"name": "inspection.txt", "content": "Original words"}
    ).result["file"]
    checked = run_tool(fake_openai, rpc, "CheckDocument", {"id": created["id"]})
    assert checked.result["verification"]["content"] == "not_applicable"


def test_worker_failure_cleans_descendants_and_cannot_publish(
    monkeypatch: pytest.MonkeyPatch, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import os
    from typing import Any

    killed: list[tuple[int, int]] = []

    class FailedWorker:
        pid = 99999999
        returncode = 0

        async def communicate(self, _: bytes) -> tuple[bytes, bytes]:
            return b'{"error":"Renderer worker crashed"}', b""

        async def wait(self) -> int:
            return 0

    async def start(*_: Any, **__: Any) -> FailedWorker:
        return FailedWorker()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)

    def kill_group(pid: int, sig: int) -> None:
        killed.append((pid, sig))

    monkeypatch.setattr(os, "killpg", kill_group)
    called = run_tool(
        fake_openai, rpc, "WriteDocument", {"name": "failed.pdf", "content": "Never publish"}
    )
    assert "Renderer worker crashed" in called.result["error"]
    assert killed == [(99999999, signal.SIGKILL)]
    assert rpc.call("artifact.list")["files"] == []
