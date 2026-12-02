"""The words of an OpenDocument file, read in time however long its tables run
(.scratch/files-and-documents/issues/06-read-old-and-unusual-formats.md)."""

import io
import time
import zipfile

from atlas.integrations import plain_formats

_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"


def _ods(rows: int) -> bytes:
    cells = "".join(
        f"<table:table-row><table:table-cell><text:p>Account {n}</text:p></table:table-cell>"
        f"<table:table-cell><text:p>{n * 10}</text:p></table:table-cell></table:table-row>"
        for n in range(rows)
    )
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
        f' xmlns:text="{_TEXT}" xmlns:table="{_TABLE}"><office:body>'
        f"<text:p>Deals this quarter</text:p>"
        f'<table:table table:name="Deals">{cells}</table:table>'
        "</office:body></office:document-content>"
    )
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("content.xml", content)
    return held.getvalue()


def test_a_spreadsheet_of_thousands_of_rows_reads_in_well_under_a_second() -> None:
    content = _ods(4000)

    began = time.monotonic()
    words = plain_formats.odf_text(content).splitlines()
    took = time.monotonic() - began

    assert words[:4] == ["Deals this quarter", "# Deals", "Account 0,0", "Account 1,10"]
    assert words[-1] == "Account 3999,39990" and len(words) == 4002
    # Well under a second alone, read quadratically over a minute; the bound leaves room for load.
    assert took < 5, took
