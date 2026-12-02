"""The fake OneDrive's Excel workbooks, as Graph's workbook API serves them: a workbook's worksheets
(listed, one added), a range of a worksheet read, written (`values`) or opened up for new cells
(`insert`, shifting the rest down or right), a worksheet's used range, and its tables and their
rows (listed, one added below the table). Every change is made in the file's own bytes, so the
file's content, its eTag, and whatever downloads it show it; Graph documents no If-Match on these
calls and the fake takes none."""

import io
import re
from typing import TYPE_CHECKING, Any, cast

import httpx
import openpyxl
from openpyxl.utils.cell import get_column_letter, range_boundaries
from openpyxl.worksheet.table import Table
from openpyxl.worksheet.worksheet import Worksheet

if TYPE_CHECKING:
    from tests.fakes.onedrive_files import OneDriveBox

type Json = dict[str, Any]

_WORKBOOK = re.compile(r"/drives/([^/]+)/items/([^/]+)/workbook/(.+)")
_RANGE = re.compile(r"worksheets/([^/]+)/range\(address='([^']+)'\)(/insert)?")


def workbook_answer(
    drive: "OneDriveBox", request: httpx.Request, body: Json | None, path: str
) -> httpx.Response | None:
    """Graph's answer to a workbook request, None for a request that isn't one."""
    found = _WORKBOOK.fullmatch(path)
    if found is None:
        return None
    drive_id, item_id, rest = found.groups()
    file = drive.find(drive_id, item_id)
    if file is None:
        return _error(404, "itemNotFound", "The resource could not be found.")
    book = openpyxl.load_workbook(io.BytesIO(file.content))
    method = request.method
    answer = _answer(book, method, rest, body or {})
    if answer is None:
        return _error(400, "BadRequest", f"The fake has no workbook {method} {rest}.")
    if method != "GET" and answer.status_code < 300:
        out = io.BytesIO()
        book.save(out)
        file.content = out.getvalue()
    return answer


def _answer(book: openpyxl.Workbook, method: str, rest: str, body: Json) -> httpx.Response | None:
    if rest == "worksheets" and method == "GET":
        listed = [{"id": s.title, "name": s.title, "position": n} for n, s in enumerate(book)]
        return httpx.Response(200, json={"value": listed})
    if rest == "worksheets/add" and method == "POST":
        added = book.create_sheet(str(body.get("name") or f"Sheet{len(book.sheetnames) + 1}"))
        return httpx.Response(201, json={"id": added.title, "name": added.title})
    if rest == "tables" and method == "GET":
        listed = [{"id": name, "name": name} for sheet in book for name in sheet.tables]
        return httpx.Response(200, json={"value": listed})
    if found := re.fullmatch(r"tables/([^/]+)/rows(/add)?", rest):
        return _table_rows(book, found[1], method, bool(found[2]), body)
    if found := re.fullmatch(r"worksheets/([^/]+)/usedRange", rest):
        sheet = _sheet(book, found[1])
        if sheet is None or method != "GET":
            return None
        return httpx.Response(200, json=_range(sheet, sheet.dimensions))
    if found := _RANGE.fullmatch(rest):
        sheet = _sheet(book, found[1])
        if sheet is None:
            return _error(404, "ItemNotFound", f"No worksheet {found[1]}.")
        return _ranged(sheet, found[2], method, bool(found[3]), body)
    return None


def _ranged(
    sheet: Worksheet, address: str, method: str, inserts: bool, body: Json
) -> httpx.Response | None:
    left, top, right, bottom = _bounds(address)
    if inserts and method == "POST":
        if body.get("shift") == "Down":
            sheet.insert_rows(top, bottom - top + 1)
        elif body.get("shift") == "Right":
            sheet.insert_cols(left, right - left + 1)
        else:
            return _error(400, "InvalidArgument", "shift is Down or Right.")
        return httpx.Response(200, json=_range(sheet, address))
    if method == "PATCH":
        values: list[list[object]] = body.get("values") or body.get("formulas") or []
        if len(values) != bottom - top + 1 or any(len(row) != right - left + 1 for row in values):
            return _error(400, "InvalidArgument", "The values don't fit the range.")
        for r, row in enumerate(values):
            for c, value in enumerate(row):
                sheet.cell(top + r, left + c, None if value == "" else cast(Any, value))
        return httpx.Response(200, json=_range(sheet, address))
    return httpx.Response(200, json=_range(sheet, address)) if method == "GET" else None


def _table_rows(
    book: openpyxl.Workbook, name: str, method: str, adds: bool, body: Json
) -> httpx.Response | None:
    found = next(((s, s.tables[name]) for s in book if name in s.tables), None)
    if found is None:
        return _error(404, "ItemNotFound", f"No table {name}.")
    sheet, table = found
    left, top, right, bottom = _bounds(str(table.ref))
    if not adds and method == "GET":
        rows = _range(sheet, f"{_cell(left, top + 1)}:{_cell(right, bottom)}")["values"]
        listed = [{"index": n, "values": [row]} for n, row in enumerate(rows)]
        return httpx.Response(200, json={"value": listed})
    if not adds or method != "POST":
        return None
    values: list[list[object]] = body.get("values", [])
    for r, row in enumerate(values, 1):
        for c, value in enumerate(row):
            sheet.cell(bottom + r, left + c, cast(Any, value))
    _grown(table, f"{_cell(left, top)}:{_cell(right, bottom + len(values))}")
    return httpx.Response(201, json={"index": bottom - top + len(values) - 1, "values": values})


def _grown(table: Table, ref: str) -> None:
    table.ref = ref
    if table.autoFilter is not None:
        table.autoFilter.ref = ref


def _sheet(book: openpyxl.Workbook, name: str) -> Worksheet | None:
    found = book[name] if name in book.sheetnames else None
    return found if isinstance(found, Worksheet) else None


def _range(sheet: Worksheet, address: str) -> Json:
    left, top, right, bottom = _bounds(address)
    values = [
        ["" if cell.value is None else cell.value for cell in row]
        for row in sheet.iter_rows(min_row=top, max_row=bottom, min_col=left, max_col=right)
    ]
    return {
        "address": f"{sheet.title}!{address}",
        "values": values,
        "rowCount": bottom - top + 1,
        "columnCount": right - left + 1,
    }


def _bounds(address: str) -> tuple[int, int, int, int]:
    """The range's first column, first row, last column and last row, from 1."""
    left, top, right, bottom = range_boundaries(address)
    return (left or 1, top or 1, right or left or 1, bottom or top or 1)


def _cell(column: int, row: int) -> str:
    return f"{get_column_letter(column)}{row}"


def _error(status: int, code: str, message: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": code, "message": message}})
