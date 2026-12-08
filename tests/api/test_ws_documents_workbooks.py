"""A workbook made natively: it saves calculated results and publishes none that are wrong, naming
what the cell calculated, a template keeps its style and checks the rows appended, an edit of one
input cell publishes against its own expected results, and a prospect workbook downloads with
readable rows, filters and source links, a malformed link kept as text and a long one still passing
the text check."""

import base64
import io
from pathlib import Path
from typing import Any, cast

import pytest

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


def test_create_workbook_saves_calculated_results(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    import openpyxl

    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "revenue.xlsx",
            "sheets": [
                {
                    "name": "Revenue",
                    "rows": [["Price", "Seats", "Total"], [120, 3, "=A2*B2"]],
                    "expected": {"C2": 360},
                }
            ],
        },
    )
    assert "file" in called.result, called.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": called.result["file"]["id"]})["data"]
    )
    workbook = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    assert workbook["Revenue"]["C2"].value == 360
    assert called.result["verification"]["calculation"] == "passed"


def test_wrong_calculated_result_is_not_published(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "wrong.xlsx",
            "sheets": [{"name": "Totals", "cells": {"A1": "=1+1"}, "expected": {"A1": 3}}],
        },
    )
    assert called.result["error"] == "Calculated cell Totals!A1 is 2, not the expected 3."
    assert rpc.call("artifact.list")["files"] == []


def test_workbook_template_preserves_style_and_checks_appended_rows(
    isolated_home: Path, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import openpyxl
    from openpyxl.styles import Font

    root = isolated_home / "skills" / "workbook-template"
    (root / "templates").mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: workbook-template\ndescription: Workbook template\n---\nUse the workbook."
    )
    original = openpyxl.Workbook()
    sheet = original.active
    assert sheet is not None
    sheet.title = "Revenue"
    sheet["A1"] = "Customer"
    sheet["A1"].font = Font(bold=True)
    sheet["A2"] = "Original customer"
    original.save(root / "templates" / "revenue.xlsx")
    created = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "revenue.xlsx",
            "source": {"skill": "workbook-template", "file_path": "templates/revenue.xlsx"},
            "sheets": [{"name": "Revenue", "rows": [["New customer", 120]]}],
        },
    )
    assert "file" in created.result, created.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": created.result["file"]["id"]})["data"]
    )
    result = openpyxl.load_workbook(io.BytesIO(content))["Revenue"]
    assert result["A1"].font.bold
    assert result["A2"].value == "Original customer"
    assert result["A3"].value == "New customer" and result["B3"].value == 120
    assert created.result["verification"]["content"] == "passed"


def test_prospect_workbook_download_has_readable_rows_filters_and_source_links(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import openpyxl

    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "prospects.xlsx",
            "sheets": [
                {
                    "name": "Accounts",
                    "rows": [
                        ["Account", "Research", "Source", "Fit", "Score"],
                        [
                            "Acme",
                            "Public product facts " * 30,
                            "https://example.com/product",
                            4,
                            "=D2*5",
                        ],
                        [],
                        ["Rubric", "Fit is scored from 1 to 5"],
                    ],
                    "expected": {"E2": 20},
                }
            ],
        },
    )
    assert "file" in called.result, called.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": called.result["file"]["id"]})["data"]
    )
    sheet = openpyxl.load_workbook(io.BytesIO(content))["Accounts"]
    assert sheet.freeze_panes == "A2"
    assert sheet.auto_filter.ref == "A1:E2"
    assert sheet["B2"].alignment.wrap_text is True
    assert cast(Any, sheet.row_dimensions[2]).height >= 150
    assert sheet["C2"].hyperlink.target == "https://example.com/product"
    assert isinstance(sheet["D2"].value, (float, int))
    assert openpyxl.load_workbook(io.BytesIO(content), data_only=True)["Accounts"]["E2"].value == 20
    assert called.result["verification"]["calculation"] == "passed"


def test_a_malformed_source_url_remains_text_in_the_downloadable_workbook(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import openpyxl

    malformed = "https://[broken.example/report"
    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "source-review.xlsx",
            "sheets": [{"name": "Sources", "rows": [["Source"], [malformed]]}],
        },
    )

    assert "file" in called.result, called.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": called.result["file"]["id"]})["data"]
    )
    cell = openpyxl.load_workbook(io.BytesIO(content))["Sources"]["A2"]
    assert cell.value == malformed
    assert cell.hyperlink is None


def test_an_edit_that_changes_one_input_cell_publishes_the_recalculated_copy(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import openpyxl

    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "plan.xlsx",
            "sheets": [
                {
                    "name": "Inputs",
                    "header": False,
                    "rows": [["Scenario", "Low"], ["Rate", '=IF(B1="High",2,1)']],
                    "expected": {"B2": 1},
                }
            ],
        },
    )
    assert "file" in made.result, made.result
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "plan - high.xlsx",
            "mode": "edit",
            "source": {"published_id": made.result["file"]["id"]},
            "sheets": [{"name": "Inputs", "cells": {"B1": "High"}, "expected": {"B2": 2}}],
        },
    )
    assert "file" in edited.result, edited.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": edited.result["file"]["id"]})["data"]
    )
    inputs = openpyxl.load_workbook(io.BytesIO(content), data_only=True)["Inputs"]
    assert (inputs["B1"].value, inputs["B2"].value) == ("High", 2)


def test_an_edit_is_checked_against_its_own_expected_results_not_the_earlier_versions(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    import openpyxl

    made = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "budget.xlsx",
            "sheets": [
                {"name": "Inputs", "header": False, "rows": [["Seats", 3]]},
                {
                    "name": "Summary",
                    "header": False,
                    "rows": [["Cost", "=Inputs!B1*100"]],
                    "expected": {"B1": 300},
                },
            ],
        },
    )
    assert "file" in made.result, made.result
    edited = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "budget - five seats.xlsx",
            "mode": "edit",
            "source": {"published_id": made.result["file"]["id"]},
            "sheets": [{"name": "Inputs", "cells": {"B1": 5}}],
        },
    )
    assert "file" in edited.result, edited.result
    content = base64.b64decode(
        rpc.call("artifact.read", {"id": edited.result["file"]["id"]})["data"]
    )
    assert openpyxl.load_workbook(io.BytesIO(content), data_only=True)["Summary"]["B1"].value == 500


def test_a_long_link_the_page_wraps_still_passes_the_text_check(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # A PDF's text reader puts a space where the page wraps a link mid-word.
    link = (
        "https://www.reuters.com/business/paypal-shares-fall-after-report-advent-stripe-"
        "consortium-abandons-takeover-2026-08-28"
    )
    called = run_tool(
        fake_openai,
        rpc,
        "WriteDocument",
        {
            "name": "brief.pdf",
            "title": "Stripe brief",
            "blocks": [{"text": f"[8] Reuters. {link}"}],
        },
    )
    assert "file" in called.result, called.result
