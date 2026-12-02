"""A saved spreadsheet's volatile results, in a cell or an array, and the cells that depend on them,
are never reported as bad saved formula values, as a recalculation changes them anyway."""

import io

import openpyxl

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def test_volatile_results_and_their_dependents_are_not_reported_as_bad_caches(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    created = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "random.xlsx",
            "sheets": [{"name": "Random", "rows": [["=RAND()", "=A1*2"]], "header": False}],
        },
    ).result["file"]

    inspected = run_tool(fake_openai, rpc, "CheckDocument", {"id": created["id"]})

    assert inspected.result["verification"]["calculation"] == "unavailable"
    assert "volatile" in str(inspected.result["verification"]["warnings"]).lower()


def test_array_volatile_results_are_not_reported_as_bad_caches(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from openpyxl.worksheet.formula import ArrayFormula

    name_cloud_computer()
    book = openpyxl.Workbook()
    assert book.active is not None
    book.active["A1"] = ArrayFormula(ref="A1", text="=RAND()")
    source = io.BytesIO()
    book.save(source)
    fake_cloud_computer.file("work/random.xlsx", source.getvalue())

    called = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/random.xlsx"})

    assert called.result["verification"]["calculation"] == "unavailable"
    assert "volatile" in str(called.result["verification"]["warnings"]).lower()
