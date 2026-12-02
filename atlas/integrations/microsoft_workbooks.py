"""Graph v1.0's Excel workbook operations Atlas offers in Microsoft's catalogue, written here rather
than built from Graph's description (`scripts/build_microsoft_catalogue.py` leaves the workbook's
thousands out): a workbook's worksheets, a range's cells and a worksheet's used range, and its
tables' rows, to read; and, as edits of the workbook, a worksheet added, a range's cells written,
new cells inserted and a table row added. Each edit names the workbook's eTag it was worked out
from (`If-Match`), which Atlas compares with the workbook's eTag now before sending it: Graph
documents no If-Match on workbook calls, so without that a rep's own edit made since Atlas read
the cells could be written over (.scratch/drive-files/spec.md, "Follow-up changes")."""

from typing import Any

type Json = dict[str, Any]

_ITEM = "/drives/{drive-id}/items/{driveItem-id}/workbook"
_RANGE = _ITEM + "/worksheets/{workbookWorksheet-id}/range(address='{address}')"


def _parameter(about: str, *, where: str = "path") -> Json:
    return {"in": where, "required": True, "about": about}


_FILE: Json = {
    "drive-id": _parameter("The workbook's drive: the part of its file_id before the slash"),
    "driveItem-id": _parameter("The workbook's item: the part of its file_id after the slash"),
}
_SHEET: Json = {"workbookWorksheet-id": _parameter("The worksheet's name or id")}
_ADDRESS: Json = {"address": _parameter("The range's cells in A1 notation, such as A1:C4")}
_TABLE: Json = {"workbookTable-id": _parameter("The table's name or id")}
_ETAG: Json = {
    "If-Match": _parameter(
        "The workbook's eTag (drives.GetItems with $select=eTag), read before the cells this edit"
        " is worked out from",
        where="header",
    )
}

# Each operation as the shipped catalogue lists one, its body's fields as "type: what it is".
OPERATIONS: list[Json] = [
    {
        "id": "drives.items.workbook.ListWorksheets",
        "method": "GET",
        "path": _ITEM + "/worksheets",
        "about": "List an Excel workbook's worksheets (tabs)",
        "parameters": _FILE,
    },
    {
        "id": "drives.items.workbook.worksheets.add",
        "method": "POST",
        "path": _ITEM + "/worksheets/add",
        "about": "Add a worksheet (tab) to an Excel workbook",
        "parameters": {**_FILE, **_ETAG},
        "body": {"name": "string: The new worksheet's name"},
    },
    {
        "id": "drives.items.workbook.worksheets.GetRange",
        "method": "GET",
        "path": _RANGE,
        "about": "Read a range of cells of an Excel worksheet: values, formulas, number formats",
        "parameters": {**_FILE, **_SHEET, **_ADDRESS},
    },
    {
        "id": "drives.items.workbook.worksheets.GetUsedRange",
        "method": "GET",
        "path": _ITEM + "/worksheets/{workbookWorksheet-id}/usedRange",
        "about": "Read the cells an Excel worksheet uses: its address, values and formulas",
        "parameters": {**_FILE, **_SHEET},
    },
    {
        "id": "drives.items.workbook.worksheets.UpdateRange",
        "method": "PATCH",
        "path": _RANGE,
        "about": "Write cells of an Excel worksheet: values or formulas for the whole range",
        "parameters": {**_FILE, **_SHEET, **_ADDRESS, **_ETAG},
        "body": {
            "values": "array: One row per range row, one value per cell ('' leaves it empty)",
            "formulas": "array: Formulas, in the same shape, instead of values",
            "numberFormat": "array: Number formats, in the same shape",
        },
    },
    {
        "id": "drives.items.workbook.worksheets.range.insert",
        "method": "POST",
        "path": _RANGE + "/insert",
        "about": "Insert empty cells in an Excel worksheet, shifting the others down or right",
        "parameters": {**_FILE, **_SHEET, **_ADDRESS, **_ETAG},
        "body": {"shift": "string: Down or Right"},
    },
    {
        "id": "drives.items.workbook.ListTables",
        "method": "GET",
        "path": _ITEM + "/tables",
        "about": "List an Excel workbook's tables",
        "parameters": _FILE,
    },
    {
        "id": "drives.items.workbook.tables.ListRows",
        "method": "GET",
        "path": _ITEM + "/tables/{workbookTable-id}/rows",
        "about": "Read the rows of a table in an Excel workbook",
        "parameters": {**_FILE, **_TABLE},
    },
    {
        "id": "drives.items.workbook.tables.rows.add",
        "method": "POST",
        "path": _ITEM + "/tables/{workbookTable-id}/rows/add",
        "about": "Add rows to the end of a table in an Excel workbook",
        "parameters": {**_FILE, **_TABLE, **_ETAG},
        "body": {"values": "array: One row per new row, one value per column"},
    },
]
# Why a workbook edit worked out from an older eTag isn't made.
CHANGED = (
    "The workbook changed after Atlas read it (the user may be editing it), so nothing was"
    " changed. Read its eTag and the cells again, and redo the edit from what is there now."
)
# The family the workbook operations are found by, and their tips.
FAMILY = "excel"
NOTE = (
    "First read the workbook's eTag (drives.GetItems with $select=eTag), then the cells an edit"
    " depends on (GetUsedRange or GetRange), and send that eTag as If-Match with the edit. If the"
    " user changed the workbook since, nothing is changed and Atlas reads both again and redoes"
    " it. Each edit changes the eTag, so read it again before the next one. values must have the"
    " range's shape; a value starting with = is a formula."
)
