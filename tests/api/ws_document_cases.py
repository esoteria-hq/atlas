"""What the native document tests share (tests/api/test_ws_documents_*.py): reading a deck's slide
masters and words, and a Word file whose price is split across runs."""

import io
from typing import Any, cast


def masters(content: bytes) -> tuple[bytes, list[str]]:
    """A deck's look: its slide master and the names of its layouts (its theme is the same in
    python-pptx's blank deck and the dark template, so it tells nothing)."""
    import zipfile

    from pptx import Presentation

    with zipfile.ZipFile(io.BytesIO(content)) as package:
        master = package.read("ppt/slideMasters/slideMaster1.xml")
    return master, [layout.name for layout in Presentation(io.BytesIO(content)).slide_layouts]


def deck_words(content: bytes) -> str:
    from pptx import Presentation

    shapes = cast(
        list[Any],
        [shape for slide in Presentation(io.BytesIO(content)).slides for shape in slide.shapes],
    )
    return " ".join(str(shape.text_frame.text) for shape in shapes if shape.has_text_frame)


def terms_with_a_split_price() -> bytes:
    """A Word paragraph saying "Price: 100" twice: once in one run, once split by bold."""
    import docx

    document = docx.Document()
    terms = document.add_paragraph("Price: 100 in year one, renewal ")
    terms.add_run("Price: ")
    terms.add_run("100").bold = True
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()
