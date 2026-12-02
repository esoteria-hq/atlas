"""Editing and converting a Word document natively: an edit keeps the original and what it didn't
touch, changes every place or is refused, reaches the header and keeps bold and formatting,
overwrites from the current version; a skill's template keeps its styling, Markdown characters pass
the check, and a conversion makes a real PDF."""

import base64
import io
from pathlib import Path

import pytest
from pypdf import PdfReader

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.api.ws_document_cases import terms_with_a_split_price
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_edit_word_preserves_original_and_unrelated_content(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import docx

    created = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "original.docx",
            "blocks": [{"text": "Price: 100"}, {"text": "Terms stay unchanged."}],
        },
    ).result["file"]
    original = rpc.call("artifact.read", {"id": created["id"]})["data"]
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "revised.docx",
            "source": {"id": created["id"]},
            "replacements": {"Price: 100": "Price: 120"},
        },
    )
    assert "file" in edited.result, edited.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": edited.result["file"]["id"]})["data"]
    )
    assert [p.text for p in docx.Document(io.BytesIO(content)).paragraphs] == [
        "Price: 120",
        "Terms stay unchanged.",
    ]
    assert rpc.call("artifact.read", {"id": created["id"]})["data"] == original


def test_a_word_edit_that_cant_change_every_place_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    fake_cloud_computer.file("work/terms.docx", terms_with_a_split_price())
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "revised.docx",
            "source": {"path": "work/terms.docx"},
            "replacements": {"Price: 100": "Price: 120"},
        },
    )
    assert "Price: 100" in edited.result["error"]
    assert "formatting" in edited.result["error"]
    assert rpc.call("artifact.list")["files"] == []


def test_a_word_edit_changes_every_place_and_keeps_its_formatting(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import docx

    created = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "terms.docx", "blocks": [{"text": "Price: 100"}, {"text": "Again Price: 100"}]},
    ).result["file"]
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "revised.docx",
            "source": {"id": created["id"]},
            "replacements": {"Price: 100": "Price: 120"},
        },
    )
    assert "file" in edited.result, edited.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": edited.result["file"]["id"]})["data"]
    )
    assert [p.text for p in docx.Document(io.BytesIO(content)).paragraphs] == [
        "Price: 120",
        "Again Price: 120",
    ]


def test_a_word_edit_reaches_the_header_and_keeps_bold(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    import docx

    from tests.api.cloud_computers import name_cloud_computer

    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = "Acme quote, Price: 100"
    body = document.add_paragraph("Total ")
    body.add_run("Price: 100").bold = True
    out = io.BytesIO()
    document.save(out)
    name_cloud_computer()
    fake_cloud_computer.file("work/quote.docx", out.getvalue())

    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "quote.docx",
            "source": {"path": "work/quote.docx"},
            "replacements": {"Price: 100": "Price: 120"},
        },
    )

    assert "file" in edited.result, edited.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": edited.result["file"]["id"]})["data"]
    )
    revised = docx.Document(io.BytesIO(content))
    assert revised.sections[0].header.paragraphs[0].text == "Acme quote, Price: 120"
    [_, priced] = revised.paragraphs[0].runs
    assert (priced.text, priced.bold) == ("Price: 120", True)


def test_convert_word_to_real_pdf(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    created = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "source.docx", "blocks": [{"text": "Conversion retains this sentence."}]},
    ).result["file"]
    converted = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "converted.pdf", "source": {"id": created["id"]}, "mode": "convert"},
    )
    assert "file" in converted.result, converted.result
    assert converted.result["verification"]["content"] == "unavailable"
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": converted.result["file"]["id"]})["data"]
    )
    assert (
        "Conversion retains this sentence."
        in PdfReader(io.BytesIO(content)).pages[0].extract_text()
    )


def test_explicit_text_overwrite_uses_current_source_version(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    fake_cloud_computer.file("work/notes.txt", b"Price: 100")
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "notes.txt",
            "source": {"path": "work/notes.txt"},
            "replacements": {"100": "120"},
            "overwrite": True,
        },
    )
    assert "file" in edited.result, edited.result
    writes = [
        request.body for request in fake_cloud_computer.requests if request.path == "/files/write"
    ]
    assert len(writes) == 1
    import hashlib

    assert writes[0]["expected_digest"] == hashlib.sha256(b"Price: 100").hexdigest()
    assert writes[0]["content"] == "Price: 120"


def test_skill_word_template_preserves_styling(
    isolated_home: Path, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import docx

    root = isolated_home / "skills" / "styled"
    (root / "templates").mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: styled\ndescription: Styled proposal\n---\nUse the template."
    )
    template = docx.Document()
    line = template.add_paragraph()
    line.add_run("Keep this heading").bold = True
    template.save(str(root / "templates" / "proposal.docx"))
    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "styled.docx",
            "source": {"skill": "styled", "file_path": "templates/proposal.docx"},
            "blocks": [{"text": "New offer"}],
        },
    )
    assert "file" in made.result, made.result
    content = base64.b64decode(rpc.call("artifact.read", {"id": made.result["file"]["id"]})["data"])
    document = docx.Document(io.BytesIO(content))
    assert document.paragraphs[0].runs[0].bold
    assert document.paragraphs[0].text == "Keep this heading"
    assert document.paragraphs[-1].text == "New offer"


def test_text_with_markdown_characters_passes_a_word_documents_check(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Sweep prompt B05: a link with gh_jid in it read back as gh\_jid (a Markdown rendering),
    # so the Word document failed its own check twice.
    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "drafts.docx",
            "content": "Hi {first}, see https://brex.com/careers/1?gh_jid=1 *today* & #now",
        },
    )
    assert "file" in called.result, called.result
