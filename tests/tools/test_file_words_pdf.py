"""Tests for PDF outline navigation and local CPU OCR with vision fallback in `file_words`."""

import io
import json
from pathlib import Path
from typing import Any

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from atlas import ocr_models
from atlas.integrations import file_text
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.api.test_ws_message_files import send
from tests.api.tool_results import result_item
from tests.fakes.documents import scan_with
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_vision_call

PDF = "application/pdf"
WHOLE = 2 * 1024 * 1024


def _bookmarked_long_pdf(total_pages: int = 12) -> bytes:
    buf = io.BytesIO()
    c: Any = canvas.Canvas(buf, pagesize=letter)
    for page in range(1, total_pages + 1):
        c.bookmarkPage(f"p{page}")
        if page == 1:
            c.addOutlineEntry("ARTICLE 1. OVERVIEW", "p1", level=0)
        elif page == 7:
            c.addOutlineEntry("ARTICLE 2. TERMINATION AND LIABILITY", "p7", level=0)
        c.setFont("Helvetica", 10)
        y = 750
        if page == 7:
            c.drawString(50, y, "Termination notice is 45 days and liability cap is $2,500,000.")
            y -= 18
        for row in range(38):
            c.drawString(
                50,
                y - row * 16,
                f"Page {page} clause {row}: standard commercial services terms and obligations.",
            )
        c.showPage()
    c.save()
    return buf.getvalue()


def _send_and_read(
    rpc: Rpc, fake_openai: FakeOpenAI, name: str, content: bytes, args: dict[str, Any]
) -> dict[str, Any]:
    session = rpc.call("session.create")["session_id"]
    file_id = upload(rpc, session, name, content, PDF, WHOLE)
    fake_openai.reply("Got it.")
    send(rpc, session, "Please keep this PDF", [file_id])
    call_id = f"read-{len(fake_openai.requests)}"
    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": file_id, **args}, call_id=call_id))
    fake_openai.reply("Done.")
    send(rpc, session, "Read it", [])
    return json.loads(result_item(fake_openai, call_id)["output"])


def test_long_pdf_includes_outline_and_targeted_pages_read_omits_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    content = _bookmarked_long_pdf(12)
    initial = _send_and_read(rpc, fake_openai, "msa.pdf", content, {})
    assert "outline" in initial
    assert "- ARTICLE 1. OVERVIEW (pp. 1-6)" in initial["outline"]
    assert "- ARTICLE 2. TERMINATION AND LIABILITY (pp. 7-12)" in initial["outline"]
    assert "outline" in initial["message"]

    targeted = _send_and_read(rpc, fake_openai, "msa.pdf", content, {"pages": "7"})
    assert "outline" not in targeted
    assert "45 days" in targeted["text"]
    assert "$2,500,000" in targeted["text"]


def test_scanned_pdf_uses_local_ocr_when_confident_and_falls_back_to_vision_when_low(
    fake_openai: FakeOpenAI, rpc: Rpc, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tess_dir = tmp_path / "tessdata"
    tess_dir.mkdir()
    (tess_dir / "eng.traineddata").write_bytes(b"stub")
    monkeypatch.setattr(ocr_models, "ensure_tessdata", lambda: tess_dir)

    def fake_ocr(
        _content: bytes, pages: object, *, tessdata_dir: Path
    ) -> dict[int, tuple[str, float]]:
        del pages
        assert tessdata_dir == tess_dir
        return {
            1: ("Master Commercial Lease Agreement Amount $4,750,000.00", 0.94),
            2: ("illegible", 0.31),
        }

    monkeypatch.setattr(file_text, "ocr_pdf_pages", fake_ocr)
    fake_openai.reply("Handwritten signature: Dana Lee", when=is_vision_call)

    scanned_2p = scan_with("Page 1 printed text", "Page 2 handwriting")
    result = _send_and_read(rpc, fake_openai, "lease.pdf", scanned_2p, {})

    assert "[Page 1, read with local OCR]" in result["text"]
    assert "$4,750,000.00" in result["text"]
    assert "[Page 2, read from a picture of the page]" in result["text"]
    assert "Handwritten signature: Dana Lee" in result["text"]
    assert "1 scanned page read locally with OCR." in result["message"]
    assert "1 scanned page read by looking at it." in result["message"]
    vision_calls = [b for b in fake_openai.side_requests if is_vision_call(b)]
    assert len(vision_calls) == 1
