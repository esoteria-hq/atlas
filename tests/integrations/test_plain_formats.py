"""The words of an OpenDocument file, read in time however long its tables run."""

import io
import timeit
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


def _reading_times(*rows: int) -> list[float]:
    """The quickest of nine reads of a spreadsheet of each of `rows` rows, in seconds, the sizes
    read in turn so a busy machine slows each alike."""
    contents = [_ods(each) for each in rows]
    quickest = [float("inf")] * len(rows)
    for _ in range(9):
        for at, content in enumerate(contents):
            took = timeit.timeit(lambda content=content: plain_formats.odf_text(content), number=1)
            quickest[at] = min(quickest[at], took)
    return quickest


def test_a_spreadsheet_of_thousands_of_rows_reads_in_time_that_grows_as_its_rows_do() -> None:
    words = plain_formats.odf_text(_ods(4000)).splitlines()
    small, large = _reading_times(1000, 4000)

    assert words[:4] == ["Deals this quarter", "# Deals", "Account 0,0", "Account 1,10"]
    assert words[-1] == "Account 3999,39990" and len(words) == 4002
    assert large < 8 * small, (
        f"four times the rows took {large / small:.1f} times as long: about 4 reads each row once,"
        " about 16 reads each against every other, which takes minutes at thousands of rows"
    )
    assert large < 5, f"4000 rows took {large:.1f} s"
