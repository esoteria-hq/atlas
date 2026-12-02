"""Small real files for tests: a PDF (in any script, a page per text, or scanned: pictures of
pages with no text of their own), a Word document, a workbook and a deck, each holding the words a
test gives it, built in memory."""

import importlib
import io
from datetime import date

import docx
import openpyxl
import pptx
import pypdf
from PIL import Image, ImageDraw


def pdf_with(*pages: str) -> bytes:
    """A PDF with a page saying each text (Helvetica, one line a page; Latin-1 only)."""
    return _pdf(
        [_helvetica_page(text) for text in pages],
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    )


def encrypted_pdf_with(*pages: str) -> bytes:
    """A real password-protected PDF; Atlas is not given its password."""
    writer = pypdf.PdfWriter()
    writer.append_pages_from_reader(pypdf.PdfReader(io.BytesIO(pdf_with(*pages))))
    writer.encrypt("password")
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def unicode_pdf_with(*pages: str) -> bytes:
    """A PDF with a page saying each text in any script: one glyph a character, with the
    ToUnicode map that lets a reader take the words back out."""
    glyphs = {char: number for number, char in enumerate(dict.fromkeys("".join(pages)), 1)}
    contents = [
        b"BT /F1 12 Tf 72 720 Td <"
        + "".join(f"{glyphs[c]:04X}" for c in text).encode()
        + b"> Tj ET"
        for text in pages
    ]
    mappings = [f"<{number:04X}> <{ord(char):04X}>" for char, number in glyphs.items()]
    blocks = "\n".join(
        f"{len(chunk)} beginbfchar\n" + "\n".join(chunk) + "\nendbfchar"
        for chunk in (mappings[i : i + 100] for i in range(0, len(mappings), 100))
    )
    cmap = (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
        "1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
        f"{blocks}\nendcmap CMapName currentdict /CMap defineresource pop end end"
    ).encode()
    return _pdf(
        contents,
        b"<< /Type /Font /Subtype /Type0 /BaseFont /Unicode /Encoding /Identity-H"
        b" /DescendantFonts [<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Unicode"
        b" /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /DW 500 >>]"
        b" /ToUnicode 4 0 R >>",
        extra=[_stream(cmap)],
    )


def _helvetica_page(text: str) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")


def _stream(data: bytes) -> bytes:
    return b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"


def _pdf(contents: list[bytes], font: bytes, extra: list[bytes] | None = None) -> bytes:
    """A PDF whose pages draw `contents` in `font`: objects 1 to 3 are the catalog, the page tree
    and the font, then `extra` (from 4), then each page and its contents."""
    extra = extra or []
    first_page = 4 + len(extra)
    kids = " ".join(f"{first_page + 2 * n} 0 R" for n in range(len(contents)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(contents)} >>".encode(),
        font,
        *extra,
    ]
    for n, content in enumerate(contents):
        page = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
            f" /Contents {first_page + 2 * n + 1} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        )
        objects.append(page.encode())
        objects.append(_stream(content))
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1))
    out.write(b"startxref\n%d\n%%%%EOF\n" % xref)
    return out.getvalue()


def scan_with(*writing: str) -> bytes:
    """A scanned PDF: each page a picture of a Letter page with the writing drawn on it, and no
    text of its own, as a scanner or a fax makes it."""
    pages: list[Image.Image] = []
    for words in writing:
        page = Image.new("L", (850, 1100), 255)
        ImageDraw.Draw(page).text((100, 100), words, fill=0)
        pages.append(page)
    out = io.BytesIO()
    pages[0].save(out, "PDF", resolution=100, save_all=True, append_images=pages[1:])
    return out.getvalue()


def joined(*pdfs: bytes) -> bytes:
    """One PDF of the pages of each in turn: a text PDF and a scan make a mixed one."""
    writer = pypdf.PdfWriter()
    for pdf in pdfs:
        writer.append(io.BytesIO(pdf))
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def docx_with(*paragraphs: str) -> bytes:
    document = docx.Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def xlsx_with(sheets: dict[str, list[list[object]]]) -> bytes:
    workbook = openpyxl.Workbook()
    first = workbook.active
    if first is not None:
        workbook.remove(first)
    for title, rows in sheets.items():
        sheet = workbook.create_sheet(title)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue()


def pptx_with(*slides: str) -> bytes:
    deck = pptx.Presentation()
    for words in slides:
        slide = deck.slides.add_slide(deck.slide_layouts[5])
        title = slide.shapes.title
        if title is not None:
            title.text = words
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


def structured_deck() -> bytes:
    """A deck with independent facts in its table, group, notes and chart."""
    from pptx.chart.data import ChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    table = slide.shapes.add_table(2, 2, Inches(0), Inches(0), Inches(4), Inches(1)).table
    for n, cells in enumerate([("Name", "Company"), ("Sara Lin", "Northwind")]):
        for col, value in enumerate(cells):
            table.cell(n, col).text = value
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(
        Inches(0), Inches(2), Inches(4), Inches(1)
    ).text = "Sara Lin reports to Ola Berg"
    notes = slide.notes_slide.notes_text_frame
    assert notes is not None
    notes.text = "Ola Berg is the Northwind CFO"
    data = ChartData()
    data.categories = ["Partner pipeline"]
    data.add_series("Revenue", [42])  # pyright: ignore[reportUnknownMemberType] - python-pptx leaves its chart data untyped
    slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0), Inches(4), Inches(4), Inches(2), data
    )
    output = io.BytesIO()
    deck.save(output)
    return output.getvalue()


def word_contacts() -> bytes:
    """A Word heading and a two-column table with a person and company."""
    document = docx.Document()
    document.add_heading("Partner contacts", level=1)
    table = document.add_table(rows=2, cols=2)
    for n, cells in enumerate([("Name", "Company"), ("Sara Lin", "Northwind")]):
        for col, value in enumerate(cells):
            table.cell(n, col).text = value
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def xls_with(sheets: dict[str, list[list[object]]]) -> bytes:
    """A real BIFF workbook, generated by xlwt (which provides no type stubs); a date is stored
    as Excel stores one, a number formatted as a date."""
    xlwt = importlib.import_module("xlwt")
    book = xlwt.Workbook()
    dated = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    for title, rows in sheets.items():
        sheet = book.add_sheet(title)
        for n, row in enumerate(rows):
            for col, value in enumerate(row):
                if isinstance(value, date):
                    sheet.write(n, col, value, dated)
                else:
                    sheet.write(n, col, value)
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()
