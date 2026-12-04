"""The common reader through its public functions, with real small files: data, code and web
pages known by their ending when the media type is generic or wrong, a notebook's cells and an
email file's header, words and attachments' names
(.scratch/working-files/issues/07-more-kinds-of-file-are-read.md), and a PDF's scanned pages
named and rendered for a look
(.scratch/working-files/issues/09-scanned-pages-are-read-by-looking.md)."""

import io
from pathlib import Path

import pypdf
import pytest
from PIL import Image

from atlas import paths, pictures
from atlas.integrations import file_text
from tests.fakes.documents import joined, pdf_with, scan_with

FIXTURES = Path(__file__).parent / "fixtures"


def read(name: str, media_type: str = "application/octet-stream") -> str:
    kind = file_text.readable(media_type, name)
    assert kind is not None, f"{name} as {media_type} isn't readable"
    return file_text.text_of((FIXTURES / name).read_bytes(), kind)


@pytest.mark.parametrize(
    ("name", "media_type"),
    [
        ("deploy.yaml", "application/octet-stream"),
        ("deploy.yaml", "application/x-yaml"),
        # A computer's guess names TypeScript an MPEG transport stream.
        ("pricing.ts", "video/mp2t"),
        ("pricing.ts", ""),
    ],
)
def test_data_and_code_are_known_by_their_ending_and_read_as_written(
    name: str, media_type: str
) -> None:
    assert read(name, media_type) == (FIXTURES / name).read_bytes().decode()


def test_a_web_page_reads_as_its_words() -> None:
    assert read("pricing.html") == "Pricing\n\nEnterprise is $40 a seat a month."


def test_a_notebook_reads_as_its_cells_in_order_with_outputs_cut_and_pictures_named() -> None:
    first_100_rows = "".join(f"row {n:04d}: Northwind\n" for n in range(1, 101))
    assert read("pipeline.ipynb", "application/json") == (
        "# Q3 pipeline\n"
        "\n"
        "Deals by **stage**, from `deals.csv`.\n"
        "\n"
        "```python\n"
        "import pandas as pd\n"
        'deals = pd.read_csv("deals.csv")\n'
        'print(f"Loaded {len(deals)} deals")\n'
        "deals\n"
        "```\n"
        "\n"
        "Output:\n"
        "```\n"
        "Loaded 2 deals\n"
        "```\n"
        "\n"
        "Output:\n"
        "```\n"
        "   stage  amount\n"
        "0    won   40000\n"
        "1   lost   12000\n"
        "```\n"
        "\n"
        "```python\n"
        'deals.plot.bar(x="stage", y="amount")\n'
        "```\n"
        "\n"
        "Output: a picture (image/png), not read.\n"
        "\n"
        "```python\n"
        "for n in range(1, 126):\n"
        '    print(f"row {n:04d}: Northwind")\n'
        "```\n"
        "\n"
        "Output:\n"
        "```\n"
        f"{first_100_rows}"
        "[500 more characters left out]\n"
        "```\n"
        "\n"
        "```python\n"
        'deals["region"]\n'
        "```\n"
        "\n"
        "Output:\n"
        "```\n"
        "KeyError: 'region'\n"
        "```"
    )


@pytest.mark.parametrize("media_type", ["message/rfc822", "application/octet-stream"])
def test_an_eml_reads_as_its_header_words_and_attachments_names(media_type: str) -> None:
    assert read("renewal.eml", media_type) == (
        "From: Priya Shah <priya@northwind.io>\n"
        "To: Maya Chen <maya.chen@acme.com>\n"
        "Cc: Sam Ortiz <sam@northwind.io>\n"
        "Date: Tue, 06 Oct 2026 09:15:00 +0100\n"
        "Subject: Northwind renewal — terms\n"
        "\n"
        "Hi Maya,\n"
        "\n"
        "We can renew at $38 a seat for 25 seats — terms attached.\n"
        "\n"
        "Attachments (each read by its name with inside):\n"
        "- terms.pdf (3 KB)"
    )


@pytest.mark.parametrize("media_type", ["application/vnd.ms-outlook", "application/octet-stream"])
def test_a_msg_reads_as_its_header_words_and_attachments_names(media_type: str) -> None:
    assert read("tutanota-reply.msg", media_type) == (
        'From: "bedfortest at TEST" <bedfortest@tutanota.de>\n'
        "To: Arne Möhle <arne.moehle@tutao.onmicrosoft.com>\n"
        "Date: Tue, 06 Oct 2020 09:57:46 +0000\n"
        "Subject: Re: test internal\n"
        "\n"
        "asdfasdf\n"
        "\n"
        "\n"
        "-- \n"
        "\n"
        "Sicher gesendet mit Tutanota. Holen Sie sich Ihre eigene verschlüsselte & werbefreie"
        " Mailbox: \n"
        "\n"
        "https://tutanota.com\n"
        "\n"
        "\n"
        "\n"
        "6. Okt. 2020, 11:51 AM von arne.moehle@tutao.onmicrosoft.com:\n"
        "\n"
        "Attachments (each read by its name with inside):\n"
        "- serveimage.jpg (36 KB)"
    )


def test_a_msg_with_html_words_reads_them_as_text_and_leaves_out_a_date_it_never_had() -> None:
    assert read("html-only.msg") == (
        'From: "peterpan@neverland.com" <peterpan@neverland.com>\n'
        "To: crocodile@neverland.com\n"
        "Subject: This is the subject\n"
        "\n"
        "This is a message"
    )


def stamped(scan: bytes, stamp: str) -> bytes:
    """The scan's page with `stamp` written on it as text, as a scanner or fax stamps a page
    number or a date."""
    writer = pypdf.PdfWriter(clone_from=io.BytesIO(scan))
    writer.pages[0].merge_page(pypdf.PdfReader(io.BytesIO(pdf_with(stamp))).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_a_pdfs_scanned_pages_are_those_with_no_text_or_only_a_stamp_beside_a_picture() -> None:
    pdf = joined(
        pdf_with("Master Services Agreement between Acme and Northwind"),
        scan_with("Signed: Dana Lee"),
        stamped(scan_with("Order 4471"), "10/06/2026 09:14"),
        pdf_with("Agenda"),
        pdf_with(""),
        stamped(scan_with("Terms"), "Received 2026-10-06 09:14 from +1 415 555 0100"),
    )

    read = file_text.extract(pdf, file_text.PDF)

    assert read.scanned == (2, 3, 5)
    # The LLM wiki can't look, so a page with no text at all still leaves the reading incomplete.
    assert (read.status, read.problem) == (
        "incomplete",
        "PDF pages 2, 5 are scanned: ReadMessageFile, Read or ReadConnectedFile"
        " reads them by looking.",
    )


@pytest.mark.parametrize(
    ("size", "rendered"), [((850, 1100), (1583, 2048)), ((1100, 850), (2048, 1583))]
)
def test_a_page_renders_as_a_jpeg_whose_long_side_is_what_the_model_takes(
    size: tuple[int, int], rendered: tuple[int, int]
) -> None:
    page = Image.new("L", size, 255)
    out = io.BytesIO()
    page.save(out, "PDF", resolution=100)
    pdf = joined(pdf_with("Cover"), out.getvalue())

    picture = Image.open(io.BytesIO(file_text.page_picture(pdf, 2)))

    assert (picture.format, picture.size) == ("JPEG", rendered)
    assert max(picture.size) == pictures.LONG_SIDE


def test_a_page_the_pdf_doesnt_have_is_refused_with_a_reason() -> None:
    with pytest.raises(ValueError, match="couldn't be rendered"):
        file_text.page_picture(scan_with("Signed"), 2)


def test_without_poppler_no_page_renders_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(paths, "PROGRAMS", str(tmp_path))

    assert not file_text.renders_pages()
    with pytest.raises(ValueError, match="can't read scanned pages here: poppler isn't installed"):
        file_text.page_picture(scan_with("Signed"), 1)


def test_a_kind_atlas_cant_read_is_none() -> None:
    assert file_text.readable("application/octet-stream", "design.sketch") is None
    assert file_text.readable("application/x-apple-diskimage", "setup.dmg") is None
