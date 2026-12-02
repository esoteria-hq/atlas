"""A recalculated copy is not the saved workbook: an inspection doesn't certify one as it, a
conversion returns a genuinely calculated copy and keeps the source, and a conversion never runs a
spreadsheet source that wasn't validated."""

import base64
import io
from pathlib import Path

import openpyxl
import pytest

from atlas import paths
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.api.workbook_check_cases import workbook
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def test_inspection_does_not_certify_a_recalculated_copy_as_the_saved_workbook(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    original = workbook(999)
    fake_cloud_computer.file("work/revenue.xlsx", original)
    published = run_tool(fake_openai, rpc, "PublishFile", {"path": "work/revenue.xlsx"}).result[
        "file"
    ]

    checked = run_tool(fake_openai, rpc, "CheckDocument", {"id": published["id"]})

    assert checked.result["verification"]["calculation"] == "failed"
    assert "C2" in str(checked.result["verification"]["warnings"])
    kept = rpc.call("artifact.read", {"id": published["id"]})
    assert base64.b64decode(kept["data"]) == original


def test_conversion_returns_a_genuinely_calculated_copy_and_keeps_the_source(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    original = workbook(999)
    fake_cloud_computer.file("work/revenue.xlsx", original)

    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "recalculated.xlsx",
            "mode": "convert",
            "source": {"path": "work/revenue.xlsx"},
        },
    )

    assert called.result["verification"]["calculation"] == "passed"
    kept = rpc.call("artifact.read", {"id": called.result["file"]["id"]})
    calculated = base64.b64decode(kept["data"])
    book = openpyxl.load_workbook(io.BytesIO(calculated), data_only=True)
    assert book["Sheet"]["C2"].value == 360
    assert calculated != original
    assert fake_cloud_computer.content("work/revenue.xlsx") == original


@pytest.mark.parametrize(
    "source_kind",
    ["formula", "array_formula", "data_table", "named_formula", "local_named_formula", "legacy"],
)
def test_conversion_does_not_run_unvalidated_spreadsheet_sources(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    source_kind: str,
) -> None:
    import shlex

    name_cloud_computer()
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    external = 'WEBSERVICE("https://example.com/should-not-request")'
    if source_kind in {"named_formula", "local_named_formula"}:
        from openpyxl.workbook.defined_name import DefinedName

        owner = sheet if source_kind == "local_named_formula" else book
        owner.defined_names.add(DefinedName("Remote", attr_text=external))
        sheet["A1"] = "=Remote"
    elif source_kind == "array_formula":
        from openpyxl.worksheet.formula import ArrayFormula

        sheet["A1"] = ArrayFormula(ref="A1", text="=" + external)
    elif source_kind == "data_table":
        from openpyxl.worksheet.formula import DataTableFormula

        sheet["A1"] = DataTableFormula(ref="A1")
    else:
        sheet["A1"] = "=" + external
    source = io.BytesIO()
    book.save(source)
    path = "work/source.xlsx"
    content = source.getvalue()
    if source_kind == "legacy":
        from tests.fakes.documents import xls_with

        path = "work/source.xls"
        content = xls_with({"Data": [["Original", 42]]})
    fake_cloud_computer.file(path, content)
    marker = tmp_path / "converter-called"
    converter = tmp_path / "libreoffice"
    converter.write_text("#!/bin/sh\nprintf invoked > " + shlex.quote(str(marker)) + "\nexit 1\n")
    converter.chmod(0o700)
    monkeypatch.setattr(paths, "PROGRAMS", str(tmp_path))

    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {"name": "copy.xlsx", "mode": "convert", "source": {"path": path}},
    )

    assert not marker.exists()
    expected = {
        "legacy": "Legacy or unsupported spreadsheet sources",
        "data_table": "Uninspectable spreadsheet formulas",
    }.get(source_kind, "External or executable spreadsheet formulas")
    assert expected in called.result["error"]
