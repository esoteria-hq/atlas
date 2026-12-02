"""The formats people still send that Atlas used to refuse: old Office files, RTF, OpenDocument,
Apple's iWork files, zip archives, calendar invites and contact cards, each read through
`ReadMessageFile` (.scratch/files-and-documents/issues/06-read-old-and-unusual-formats.md)."""

import io
import shutil
import tempfile
import zipfile
from pathlib import Path

import pytest

from atlas import paths
from atlas.integrations import file_text
from tests.api.rpc import Rpc
from tests.api.test_ws_email_file_attachments import asked
from tests.fakes.documents import pdf_with
from tests.fakes.fake_openai import FakeOpenAI

_ODF_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_ODF_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"


def _package(members: dict[str, bytes]) -> bytes:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as package:
        for name, content in members.items():
            package.writestr(name, content)
    return held.getvalue()


def _odf(mimetype: str, body: str) -> bytes:
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        f' xmlns:text="{_ODF_TEXT}" xmlns:table="{_ODF_TABLE}">'
        f"<office:body>{body}</office:body></office:document-content>"
    )
    return _package({"mimetype": mimetype.encode(), "content.xml": content.encode()})


def test_an_rtf_file_reads_as_its_words(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    rtf = (
        rb"{\rtf1\ansi{\fonttbl{\f0 Helvetica;}}\f0\b Renewal terms\b0\par"
        rb" Acme renews at 48,000.\par}"
    )

    read = asked(fake_openai, rpc, "terms.rtf", rtf, {})

    assert "error" not in read, read
    assert "Renewal terms" in read["text"] and "Acme renews at 48,000." in read["text"]
    assert "fonttbl" not in read["text"] and "\\par" not in read["text"]


@pytest.mark.parametrize(
    ("name", "mimetype", "body", "words"),
    [
        (
            "plan.odt",
            "application/vnd.oasis.opendocument.text",
            f'<text:h xmlns:text="{_ODF_TEXT}">Pilot plan</text:h>'
            f'<text:p xmlns:text="{_ODF_TEXT}">Start in November.</text:p>',
            ["Pilot plan", "Start in November."],
        ),
        (
            "deck.odp",
            "application/vnd.oasis.opendocument.presentation",
            f'<text:p xmlns:text="{_ODF_TEXT}">Why Atlas</text:p>',
            ["Why Atlas"],
        ),
        (
            "deals.ods",
            "application/vnd.oasis.opendocument.spreadsheet",
            f'<table:table xmlns:table="{_ODF_TABLE}" table:name="Deals">'
            f'<table:table-row><table:table-cell><text:p xmlns:text="{_ODF_TEXT}">Acme</text:p>'
            f'</table:table-cell><table:table-cell><text:p xmlns:text="{_ODF_TEXT}">120</text:p>'
            "</table:table-cell></table:table-row></table:table>",
            ["Acme,120"],
        ),
    ],
)
def test_an_opendocument_file_reads_as_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc, name: str, mimetype: str, body: str, words: list[str]
) -> None:
    read = asked(fake_openai, rpc, name, _odf(mimetype, body), {})

    assert "error" not in read, read
    assert all(word in read["text"] for word in words), read["text"]


def test_a_zip_lists_its_files_and_reads_one_by_its_own_kind(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    archive = _package({"deals.csv": b"Account,Amount\nAcme,120\n", "notes/readme.txt": b"Hi."})

    listed = asked(fake_openai, rpc, "export.zip", archive, {})
    inside = asked(fake_openai, rpc, "export.zip", archive, {"inside": "deals.csv"})

    assert "deals.csv" in listed["text"] and "notes/readme.txt" in listed["text"]
    assert (inside["name"], inside["type"]) == ("deals.csv", "CSV")
    assert "Acme,120" in inside["text"]


def test_a_zip_bomb_stops_at_the_expanded_size_limit(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    paths.config_file().write_text("file_reading:\n  expanded_mb: 1\n")
    bomb = _package({"zeros.txt": b"\0" * (3 * 1024 * 1024)})

    read = asked(fake_openai, rpc, "bomb.zip", bomb, {})

    assert "expanded size limit" in read["error"]


def test_a_calendar_invite_reads_as_its_events_with_their_times(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    invite = (
        b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nSUMMARY:Acme pilot review\r\n"
        b"DTSTART:20261104T150000Z\r\nDTEND:20261104T160000Z\r\nLOCATION:Zoom\r\n"
        b"ORGANIZER;CN=Priya Rao:mailto:priya@acme.com\r\nDESCRIPTION:Walk through the\r\n"
        b"  rollout plan.\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )

    read = asked(fake_openai, rpc, "invite.ics", invite, {})

    assert "error" not in read, read
    text = read["text"]
    assert "Acme pilot review" in text and "Zoom" in text and "Priya Rao" in text
    assert "2026-11-04 15:00" in text and "the rollout plan" in text


def test_a_contact_card_reads_as_its_contacts(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    card = (
        b"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Dan Okafor\r\nORG:Acme\r\nTITLE:IT lead\r\n"
        b"EMAIL;TYPE=work:dan@acme.com\r\nTEL;TYPE=cell:+1 555 0100\r\nEND:VCARD\r\n"
    )

    read = asked(fake_openai, rpc, "dan.vcf", card, {})

    assert "error" not in read, read
    assert all(
        word in read["text"] for word in ("Dan Okafor", "Acme", "IT lead", "dan@acme.com", "555")
    )


def test_a_pages_file_reads_through_the_preview_it_carries(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    pages = _package({"QuickLook/Preview.pdf": pdf_with("Quarterly letter to Acme")})

    read = asked(fake_openai, rpc, "letter.pages", pages, {})

    assert "error" not in read, read
    assert "Quarterly letter to Acme" in read["text"]


def test_a_keynote_file_atlas_cant_convert_says_it_needs_the_cloud_computer(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(file_text, "converts_office", lambda: False)
    keynote = _package({"Index/Document.iwa": b"\x00\x01", "preview.jpg": b"\xff\xd8\xff"})

    read = asked(fake_openai, rpc, "pitch.key", keynote, {})

    assert "needs the cloud computer" in read["error"]


@pytest.mark.skipif(shutil.which("soffice") is None, reason="LibreOffice converts old Office")
@pytest.mark.parametrize("ending", ["doc", "ppt"])
def test_an_old_office_file_is_converted_and_read(
    fake_openai: FakeOpenAI, rpc: Rpc, ending: str
) -> None:
    from atlas.integrations.document_office import convert

    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / ("terms.docx" if ending == "doc" else "terms.pptx")
        if ending == "doc":
            import docx

            document = docx.Document()
            document.add_paragraph("Acme renews at 48,000.")
            document.save(str(source))
        else:
            import pptx

            deck = pptx.Presentation()
            slide = deck.slides.add_slide(deck.slide_layouts[1])
            title = slide.shapes.title
            assert title is not None
            title.text = "Acme renews at 48,000."
            deck.save(str(source))
        old = convert(source, ending, Path(folder)).read_bytes()

    read = asked(fake_openai, rpc, "terms." + ending, old, {})

    assert "error" not in read, read
    assert "Acme renews at 48,000." in read["text"]
