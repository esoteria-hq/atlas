"""An array formula's whole output range in a saved spreadsheet has its saved values compared with
an independent recalculation."""

import base64
import io
import zipfile

import openpyxl
import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(("cached", "calculation"), [(999, "failed"), (4, "passed")])
def test_array_output_range_caches_are_checked(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    cached: int,
    calculation: str,
) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    name_cloud_computer()
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet["A1"] = ArrayFormula(ref="A1:B1", text="=TRANSPOSE(A3:A4)")
    sheet["B1"] = cached
    sheet["A3"] = 3
    sheet["A4"] = 4
    source = io.BytesIO()
    book.save(source)
    prepared = io.BytesIO()
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(prepared, "w") as target:
        for item in original.infolist():
            data = original.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b"</f><v></v>", b"</f><v>3</v>")
            target.writestr(item, data)
    content = prepared.getvalue()
    fake_cloud_computer.file("work/array.xlsx", content)

    called = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/array.xlsx"})

    assert called.result["verification"]["calculation"] == calculation
    if calculation == "failed":
        assert "B1" in str(called.result["verification"]["warnings"])
    file = called.result["file"]
    assert base64.b64decode(rpc.call("artifact.read", {"id": file["id"]})["data"]) == content
