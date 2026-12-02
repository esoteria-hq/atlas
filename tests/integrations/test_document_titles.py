"""A PDF or Word file shows one title: `title` at the top, unless its content opens with a
level-1 heading, which then stands as the title on the page while the file keeps `title` as its
own (Phase B 2026-11-03: a triage PDF opened with two stacked titles)."""

import io

import docx
from pypdf import PdfReader

from atlas.document_models import Block, DocumentSpec
from atlas.integrations.document_modern import word, words
from atlas.integrations.document_pdf import pdf

TITLE = "Server 2: root disk at 85% - triage"
HEADING = "Server 2: root disk at 85%, still in alarm"


def _spec(name: str, *blocks: Block) -> DocumentSpec:
    return DocumentSpec(name=name, title=TITLE, blocks=list(blocks))


def test_a_pdf_opening_with_its_own_heading_prints_one_title() -> None:
    content = pdf(_spec("triage.pdf", Block(kind="heading", text=HEADING), Block(text="Found.")))

    reader = PdfReader(io.BytesIO(content))
    text = reader.pages[0].extract_text()
    assert HEADING in text
    assert TITLE not in text
    assert reader.metadata is not None and reader.metadata.title == TITLE


def test_a_pdf_without_its_own_heading_prints_the_title() -> None:
    content = pdf(_spec("triage.pdf", Block(kind="heading", text="Findings", level=2)))

    assert TITLE in PdfReader(io.BytesIO(content)).pages[0].extract_text()


def test_a_word_file_opening_with_its_own_heading_prints_one_title() -> None:
    content = word(_spec("triage.docx", Block(kind="heading", text=HEADING)), b"")

    text = words(content, ".docx")
    assert HEADING in text
    assert TITLE not in text
    assert docx.Document(io.BytesIO(content)).core_properties.title == TITLE
