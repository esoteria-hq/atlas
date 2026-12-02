"""The PDF a fake drive makes of an Office file, as Drive's export and Graph's `?format=pdf` do: a
blank page for each page a Word document's page breaks make, each slide of a deck, one for a
workbook."""

import io
import re
import zipfile

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def pdf_of(pages: int) -> bytes:
    """A PDF of `pages` blank pages."""
    import pypdf

    writer = pypdf.PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(612, 792)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def pages_of(content: bytes) -> int:
    """How many pages the Office file `content` prints on."""
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        names = package.namelist()
        if "word/document.xml" in names:
            return 1 + package.read("word/document.xml").decode().count('w:type="page"')
        slides = sum(1 for name in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", name))
        return slides or 1


def office_pdf(content: bytes) -> bytes:
    return pdf_of(pages_of(content))
