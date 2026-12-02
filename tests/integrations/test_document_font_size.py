"""A new Word file's body text is the size `font_size` asks for, as a PDF's is. Word ignored it, so
Atlas shrinking a brief to fit one page saw the same page count at 6, 9 and 12 points and kept
rewriting it (.scratch/verification-2026-11-03/issues/49-document-check-twice.md). A file started
from a source keeps that file's own sizes."""

import io
from typing import cast

import docx
from docx.document import Document
from docx.shared import Length, Pt
from docx.styles.style import ParagraphStyle

from atlas.document_models import Block, DocumentSpec
from atlas.integrations.document_modern import word


def _normal(document: Document) -> ParagraphStyle:
    return cast(ParagraphStyle, document.styles["Normal"])


def _body_size(content: bytes) -> Length | None:
    return _normal(docx.Document(io.BytesIO(content))).font.size


def test_a_new_word_files_body_text_is_the_size_asked_for() -> None:
    for size in (6, 9, 12):
        content = word(
            DocumentSpec(name="brief.docx", font_size=size, blocks=[Block(text="Hi")]), b""
        )

        assert _body_size(content) == Pt(size)


def test_a_word_file_from_a_source_keeps_its_own_body_size() -> None:
    source = docx.Document()
    _normal(source).font.size = Pt(14)
    out = io.BytesIO()
    source.save(out)

    content = word(DocumentSpec(name="brief.docx", blocks=[Block(text="More")]), out.getvalue())

    assert _body_size(content) == Pt(14)
