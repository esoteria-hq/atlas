"""A published spreadsheet's sheets for the preview's grid."""

import io
from datetime import date

import openpyxl
import pytest

from atlas.api import file_reads
from atlas.api.contracts.rpc import RpcErrorCode
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import run_tool
from tests.fakes.documents import xls_with, xlsx_with
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI


def publish(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    path: str,
    content: bytes,
) -> str:
    name_cloud_computer()
    fake_cloud_computer.file(path, content)
    called = run_tool(fake_openai, rpc, "PublishFile", {"path": path})
    return called.result["file"]["id"]


def test_each_sheet_comes_back_with_its_rows_as_the_cells_show_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    workbook = xlsx_with(
        {
            "Pipeline": [["Deal", "Amount"], ["Acme", 18240], ["Globex", 9500.5]],
            "Notes": [["Renews in March"]],
        }
    )
    file_id = publish(fake_openai, rpc, fake_cloud_computer, "work/pipeline.xlsx", workbook)

    assert rpc.call("artifact.sheets", {"id": file_id}) == {
        "sheets": [
            {
                "name": "Pipeline",
                "rows": [["Deal", "Amount"], ["Acme", "18240"], ["Globex", "9500.5"]],
                "truncated": False,
            },
            {"name": "Notes", "rows": [["Renews in March"]], "truncated": False},
        ],
        "drive_state": None,
    }


def test_a_sheet_past_the_grid_size_is_cut_short_and_says_so(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert (
        file_reads._MOST_SHEET_ROWS,  # pyright: ignore[reportPrivateUsage] - checks the shipped grid limit before shrinking it for the test
        file_reads._MOST_SHEET_COLUMNS,  # pyright: ignore[reportPrivateUsage] - checks the shipped grid limit before shrinking it for the test
    ) == (10_000, 100)
    monkeypatch.setattr(file_reads, "_MOST_SHEET_ROWS", 25)
    monkeypatch.setattr(file_reads, "_MOST_SHEET_COLUMNS", 10)
    wide: list[list[object]] = [list(range(15))]
    medium: list[list[object]] = [[n] for n in range(12)]
    long: list[list[object]] = [[n] for n in range(30)]
    workbook = xlsx_with({"Wide": wide, "Medium": medium, "Long": long})
    file_id = publish(fake_openai, rpc, fake_cloud_computer, "work/big.xlsx", workbook)

    wide_sheet, medium_sheet, long_sheet = rpc.call("artifact.sheets", {"id": file_id})["sheets"]

    assert (len(wide_sheet["rows"][0]), wide_sheet["truncated"]) == (10, True)
    assert (len(medium_sheet["rows"]), medium_sheet["truncated"]) == (12, False)
    assert medium_sheet["rows"][-1] == ["11"]
    assert (len(long_sheet["rows"]), long_sheet["truncated"]) == (25, True)
    assert long_sheet["rows"][-1] == ["24"]


def test_a_file_that_is_not_a_workbook_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    file_id = publish(fake_openai, rpc, fake_cloud_computer, "work/broken.xlsx", b"not a workbook")

    with pytest.raises(RpcError) as refused:
        rpc.call("artifact.sheets", {"id": file_id})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


def test_a_file_no_longer_kept_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("artifact.sheets", {"id": "gone"})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


def test_dates_percentages_and_whole_numbers_read_as_the_sheet_shows_them(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Renewal", "Discount", "Seats"])
    sheet.append([date(2026, 3, 1), 0.15, 40.0])
    sheet["B2"].number_format = "0%"
    out = io.BytesIO()
    book.save(out)
    file_id = publish(fake_openai, rpc, fake_cloud_computer, "work/renewals.xlsx", out.getvalue())

    [shown] = rpc.call("artifact.sheets", {"id": file_id})["sheets"]

    assert shown["rows"] == [["Renewal", "Discount", "Seats"], ["2026-03-01", "15%", "40"]]


def test_an_old_excel_file_reads_its_dates_and_whole_numbers_as_shown(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    workbook = xls_with({"Renewals": [["Renewal", "Seats"], [date(2026, 3, 1), 40]]})
    file_id = publish(fake_openai, rpc, fake_cloud_computer, "work/renewals.xls", workbook)

    [shown] = rpc.call("artifact.sheets", {"id": file_id})["sheets"]

    assert shown["rows"] == [["Renewal", "Seats"], ["2026-03-01", "40"]]


def test_blank_cells_past_the_last_value_are_not_shown_or_counted_as_cut(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(file_reads, "_MOST_SHEET_ROWS", 25)
    monkeypatch.setattr(file_reads, "_MOST_SHEET_COLUMNS", 10)
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Deal", "Amount"])
    # Formatting far past the values makes openpyxl read those rows and columns as blank cells.
    sheet.cell(row=40, column=15).number_format = "0%"
    out = io.BytesIO()
    book.save(out)
    file_id = publish(fake_openai, rpc, fake_cloud_computer, "work/formatted.xlsx", out.getvalue())

    [shown] = rpc.call("artifact.sheets", {"id": file_id})["sheets"]

    assert shown == {"name": "Sheet", "rows": [["Deal", "Amount"]], "truncated": False}
