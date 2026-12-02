"""A file Atlas makes keeps its source beside it, and an edit changes the source and rebuilds the
file, never patching the finished one (.scratch/files-and-documents/issues/12)."""

import base64
import io
import zipfile
from typing import Any, cast

from pypdf import PdfReader

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI


def _bytes(rpc: Rpc, file_id: str) -> bytes:
    return base64.b64decode(rpc.call("artifact.read", {"id": file_id})["data"])


def test_a_deck_edit_rebuilds_from_its_source_in_the_same_slide_order(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import pptx

    slides = [
        {"title": "Why Acme", "body": ["Renewal is due"]},
        {"title": "The plan", "body": ["Pilot in November"]},
        {"title": "Pricing", "body": ["48,000 a year"]},
    ]
    made = run_tool(fake_openai, rpc, "WriteDocument", {"name": "acme.pptx", "slides": slides})
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "acme.pptx",
            "source": {"id": made.result["file"]["id"]},
            "replacements": {"Pricing": "Pricing for 2027"},
        },
    )

    assert "file" in edited.result, edited.result
    deck = pptx.Presentation(io.BytesIO(_bytes(rpc, edited.result["file"]["id"])))
    titles = [slide.shapes.title.text for slide in deck.slides if slide.shapes.title]
    assert titles == ["Why Acme", "The plan", "Pricing for 2027"]
    assert edited.result["verification"]["structure"] == "passed"


def test_a_pdf_gains_a_page_in_the_middle_through_its_source(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    blocks = [
        {"text": "Page one: the summary."},
        {"kind": "page_break"},
        {"text": "Page two: the terms."},
    ]
    made = run_tool(fake_openai, rpc, "WriteDocument", {"name": "plan.pdf", "blocks": blocks})
    middle = [blocks[0], blocks[1], {"text": "New page: the pilot."}, blocks[1], blocks[2]]
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "plan.pdf", "source": {"id": made.result["file"]["id"]}, "blocks": middle},
    )

    assert "file" in edited.result, edited.result
    pages = [
        page.extract_text()
        for page in PdfReader(io.BytesIO(_bytes(rpc, edited.result["file"]["id"]))).pages
    ]
    assert len(pages) == 3 and "New page: the pilot." in pages[1]


def test_a_pdf_phrase_is_replaced_through_its_source(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "quote.pdf", "blocks": [{"text": "Price: 100 a seat."}]},
    )
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "quote.pdf",
            "source": {"id": made.result["file"]["id"]},
            "replacements": {"Price: 100": "Price: 120"},
        },
    )

    assert "file" in edited.result, edited.result
    [page] = PdfReader(io.BytesIO(_bytes(rpc, edited.result["file"]["id"]))).pages
    assert "Price: 120 a seat." in (page.extract_text() or "")


def test_inspecting_a_file_atlas_made_gives_its_source(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "notes.docx", "blocks": [{"text": "Call Priya."}]},
    )

    read = run_tool(fake_openai, rpc, "CheckDocument", {"id": made.result["file"]["id"]})

    assert read.result["source"]["blocks"][0]["text"] == "Call Priya."


def test_a_deck_from_a_template_the_user_picked_keeps_its_theme_on_every_slide(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import pptx

    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "acme.pptx",
            "source": {"skill": "pptx", "file_path": "templates/dark.pptx"},
            "slides": [
                {"title": "Why Acme", "body": ["Renewal is due"]},
                {"title": "The plan", "body": ["Pilot in November"]},
                {"title": "Pricing", "body": ["48,000 a year"]},
            ],
        },
    )

    assert "file" in made.result, made.result
    deck = pptx.Presentation(io.BytesIO(_bytes(rpc, made.result["file"]["id"])))
    backgrounds: set[str] = {
        str(cast(Any, slide.slide_layout.background.fill).fore_color.rgb) for slide in deck.slides
    }
    assert len(deck.slides) == 3 and backgrounds == {"14161F"}


def _picture_holding(words: str) -> str:
    """A small PNG, as base64, whose base64 holds `words`."""
    from PIL import Image

    for shade in range(65_536):
        out = io.BytesIO()
        Image.new("RGB", (2, 2), (shade % 256, shade // 256, 7)).save(out, "PNG")
        data = base64.b64encode(out.getvalue()).decode()
        if words in data:
            return data
    raise AssertionError(f"No picture's base64 holds {words!r}.")


def test_a_replacement_changes_only_the_words_never_a_picture(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import docx

    picture = _picture_holding("Q3")
    blocks = [{"text": "The plan for next quarter."}, {"kind": "image", "image": picture}]
    made = run_tool(fake_openai, rpc, "WriteDocument", {"name": "plan.docx", "blocks": blocks})
    source = {"id": made.result["file"]["id"]}

    refused = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "plan.docx", "source": source, "replacements": {"Q3": "Q4"}},
    )
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "plan.docx", "source": source, "replacements": {"next quarter": "Q3"}},
    )

    assert "isn't in the file's text" in refused.result["error"], refused.result
    assert "file" in edited.result, edited.result
    content = _bytes(rpc, edited.result["file"]["id"])
    document = docx.Document(io.BytesIO(content))
    assert [p.text for p in document.paragraphs if p.text] == ["The plan for Q3."]
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        names = [name for name in package.namelist() if name.startswith("word/media/")]
        assert [package.read(name) for name in names] == [base64.b64decode(picture)]
