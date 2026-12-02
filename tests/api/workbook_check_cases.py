"""What the saved spreadsheet check tests share (tests/api/test_workbook_saved_checks_*.py): a
workbook whose saved formula value is the one given."""

import io
import zipfile

import openpyxl


def workbook(cached: int) -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Seats", "Price", "Total"])
    sheet.append([3, 120, "=A2*B2"])
    raw = io.BytesIO()
    book.save(raw)
    changed = io.BytesIO()
    with zipfile.ZipFile(raw) as source, zipfile.ZipFile(changed, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b"<f>A2*B2</f><v></v>", f"<f>A2*B2</f><v>{cached}</v>".encode())
            target.writestr(item, data)
    return changed.getvalue()
