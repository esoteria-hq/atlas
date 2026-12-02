"""A workbook saved with formulas but no calculated values (openpyxl writes them so) is not
calculated yet, which the saved-values check says, rather than calling every formula wrong."""

import io

import openpyxl

from atlas.document_models import Verification
from atlas.integrations.document_workbook import check_saved


def workbook(value: str | int) -> bytes:
    book = openpyxl.Workbook()
    book.active["A1"] = value  # pyright: ignore[reportOptionalSubscript] - a new workbook always has an active sheet
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_formulas_saved_without_values_are_not_calculated_rather_than_wrong() -> None:
    # Review of PR 109: a workbook Atlas wrote with openpyxl and published was reported as
    # "Saved formula values differ from independent recalculation".
    verification = Verification(calculation="passed")
    check_saved(workbook("=1+1"), workbook(2), verification)
    assert verification.calculation == "unavailable"
    assert "without calculated formula values" in verification.warnings[0]
