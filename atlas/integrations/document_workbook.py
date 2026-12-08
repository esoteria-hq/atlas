"""Editable workbooks and genuine cached formula verification after office recalculation."""

import importlib
import io
import math
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from atlas.document_models import DocumentSpec, Verification
from atlas.integrations.document_office import convert


def workbook(spec: DocumentSpec, source: bytes) -> bytes:
    module: Any = importlib.import_module("openpyxl")
    styles: Any = importlib.import_module("openpyxl.styles")
    charts: Any = importlib.import_module("openpyxl.chart")
    book = (
        module.load_workbook(io.BytesIO(source), keep_links=False) if source else module.Workbook()
    )
    if not source and spec.sheets:
        book.remove(book.active)
    for item in spec.sheets:
        sheet = book[item.name] if item.name in book.sheetnames else book.create_sheet(item.name)
        for row in item.rows:
            sheet.append(row)
        for address, value in item.cells.items():
            if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,6}", address):
                raise ValueError("Use an Excel cell address such as A2.")
            sheet[address] = value
        if item.header and item.rows and not source:
            _format_table(sheet, styles)
        for chart_spec in item.charts:
            kind = chart_spec.get("kind", "bar")
            chart_type = {
                "bar": charts.BarChart,
                "line": charts.LineChart,
                "pie": charts.PieChart,
            }.get(kind)
            if chart_type is None:
                raise ValueError("Choose bar, line or pie for this workbook chart.")
            chart = chart_type()
            chart.title = str(chart_spec.get("title", ""))
            data = charts.Reference(sheet, range_string=item.name + "!" + str(chart_spec["range"]))
            chart.add_data(data, titles_from_data=True)
            sheet.add_chart(chart, str(chart_spec.get("position", "E2")))
    formula_cells(book)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _format_table(sheet: Any, styles: Any) -> None:
    sheet.freeze_panes = "A2"
    for cell in sheet[1]:
        cell.font = styles.Font(bold=True)
        cell.fill = styles.PatternFill("solid", fgColor="E8EDF2")
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = min(
            40, max(12, max(len(str(c.value or "")) for c in column) + 2)
        )
    table_end = 1
    in_table = True
    for row in sheet:
        if in_table and any(cell.value is not None for cell in row):
            table_end = row[0].row
        else:
            in_table = False
        height = 15
        for cell in row:
            cell.alignment = styles.Alignment(wrap_text=True, vertical="top")
            width = sheet.column_dimensions[cell.column_letter].width
            lines = sum(
                max(1, math.ceil(len(line) / max(1, width - 2)))
                for line in str(cell.value or "").split("\n")
            )
            height = max(height, 15 * lines)
            if isinstance(cell.value, str):
                try:
                    link = (
                        urlsplit(cell.value)
                        if cell.value.startswith(("https://", "http://"))
                        else None
                    )
                except ValueError:
                    link = None
                if link and link.hostname and not any(char.isspace() for char in cell.value):
                    cell.hyperlink = cell.value
                    cell.font = styles.Font(color="0563C1", underline="single")
        sheet.row_dimensions[row[0].row].height = min(409.5, height)
    sheet.auto_filter.ref = f"A1:{sheet.cell(table_end, sheet.max_column).coordinate}"


def _formula_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(text := getattr(value, "text", None), str):
        return text
    raise ValueError("Uninspectable spreadsheet formulas need a separate authorized workflow.")


def _expressions(book: Any) -> Iterator[str]:
    for scope in [book, *book]:
        for name in scope.defined_names.values():
            yield "=" + _formula_text(name.attr_text).removeprefix("=")
    for sheet in book:
        for row in sheet:
            for cell in row:
                if cell.data_type == "f":
                    yield _formula_text(cell.value)


def formula_cells(book: Any) -> list[tuple[str, str]]:
    """Name formula outputs and reject opaque, executable or network formulas before calculation."""
    for expression in _expressions(book):
        _refuse_external(expression)
    found: list[tuple[str, str]] = []
    for sheet in book:
        for row in sheet:
            for cell in row:
                if cell.data_type == "f":
                    reference = getattr(cell.value, "ref", None)
                    if reference is None:
                        found.append((sheet.title, cell.coordinate))
                    else:
                        for outputs in sheet[
                            reference if ":" in reference else f"{reference}:{reference}"
                        ]:
                            found.extend((sheet.title, output.coordinate) for output in outputs)
    return found


def _refuse_external(expression: str) -> None:
    if any(
        word in expression.upper()
        for word in ["WEBSERVICE", "HYPERLINK", "DDE", "[", "HTTP:", "HTTPS:", "FILE:"]
    ):
        raise ValueError(
            "External or executable spreadsheet formulas need a separate authorized workflow."
        )


def validate_source(content: bytes) -> None:
    """Refuse external and executable XLSX formulas before a converter can open the source."""
    module: Any = importlib.import_module("openpyxl")
    formula_cells(module.load_workbook(io.BytesIO(content), data_only=False, keep_links=False))


def recalculate(source: Path, root: Path, verification: Verification) -> bytes:
    module: Any = importlib.import_module("openpyxl")
    book = module.load_workbook(source, data_only=False, keep_links=False)
    formulas = formula_cells(book)
    if not formulas:
        return source.read_bytes()
    # Saving a formula workbook clears stale caches; conversion must evaluate every formula.
    uncalculated = root / "uncalculated.xlsx"
    book.save(uncalculated)
    try:
        output = convert(uncalculated, "xlsx", root)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        verification.calculation = "unavailable"
        verification.warnings.append(str(error))
        return source.read_bytes()
    calculated = module.load_workbook(output, data_only=True, keep_links=False)
    if any(
        calculated[sheet][address].value is None or calculated[sheet][address].data_type == "e"
        for sheet, address in formulas
    ):
        raise ValueError("Workbook recalculation left missing values or formula errors.")
    verification.calculation = "passed"
    return output.read_bytes()


def check_saved(content: bytes, calculated: bytes, verification: Verification) -> None:
    """Compare retained formula caches to independent calculation; never rewrite saved bytes."""
    if verification.calculation != "passed":
        return
    module: Any = importlib.import_module("openpyxl")
    formulas = module.load_workbook(io.BytesIO(content), data_only=False, keep_links=False)
    tokenizer: Any = importlib.import_module("openpyxl.formula").Tokenizer
    volatile = {
        "NOW",
        "TODAY",
        "RAND",
        "RANDBETWEEN",
        "RANDARRAY",
        "OFFSET",
        "INDIRECT",
        "CELL",
        "INFO",
    }
    if any(
        token.type == "FUNC"
        and token.subtype == "OPEN"
        and token.value[:-1].rsplit(".", 1)[-1].upper() in volatile
        for expression in _expressions(formulas)
        for token in tokenizer(expression).items
    ):
        verification.calculation = "unavailable"
        verification.warnings.append(
            "Saved values include volatile formulas or their dependents; separate recalculations "
            "cannot establish that their original cached values were wrong."
        )
        return
    saved = module.load_workbook(io.BytesIO(content), data_only=True, keep_links=False)
    checked = module.load_workbook(io.BytesIO(calculated), data_only=True, keep_links=False)
    mismatches: list[str] = []
    uncached: list[str] = []
    for sheet, address in formula_cells(formulas):
        actual = saved[sheet][address].value
        expected = checked[sheet][address].value
        if actual is None and expected is not None:
            # Saved without a calculated value, as openpyxl and other non-calculating writers
            # save formulas: not calculated yet, which is not a wrong value.
            uncached.append(f"{sheet}!{address}")
            continue
        matches = actual == expected
        if (
            isinstance(actual, int | float)
            and not isinstance(actual, bool)
            and isinstance(expected, int | float)
            and not isinstance(expected, bool)
        ):
            matches = math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12)
        elif isinstance(actual, bool) != isinstance(expected, bool):
            matches = False
        if not matches:
            mismatches.append(f"{sheet}!{address}")
    if mismatches:
        verification.calculation = "failed"
        verification.warnings.append(
            "Saved formula values differ from independent recalculation at "
            + ", ".join(mismatches[:20])
            + ". Create a recalculated copy instead of writing formula caches."
        )
    elif uncached:
        verification.calculation = "unavailable"
        verification.warnings.append(
            "The workbook was saved without calculated formula values ("
            + ", ".join(uncached[:20])
            + "); apps that don't recalculate on open show them blank. Make a recalculated copy "
            "(mode convert) for values everyone sees."
        )


def check(
    spec: DocumentSpec, content: bytes, verification: Verification, source: bytes = b""
) -> None:
    module: Any = importlib.import_module("openpyxl")
    book = module.load_workbook(io.BytesIO(content), data_only=True, keep_links=False)
    for page in book:
        if any(cell.data_type == "e" for row in page for cell in row):
            raise ValueError("Workbook contains formula errors.")
    formulas = module.load_workbook(io.BytesIO(content), data_only=False, keep_links=False)
    baseline = None
    if source and source.startswith(b"PK"):
        baseline = module.load_workbook(io.BytesIO(source), data_only=False, keep_links=False)
    for sheet in spec.sheets:
        if sheet.name not in book.sheetnames:
            raise ValueError("Workbook readback is missing a requested sheet.")
        for address, value in sheet.cells.items():
            actual = formulas[sheet.name][address].value
            if actual != value and not (actual is None and value == ""):
                raise ValueError(f"Workbook readback differs at {sheet.name}!{address}.")
        if spec.mode not in {"inspect", "convert"}:
            offset = 0
            if baseline is not None and sheet.name in baseline.sheetnames:
                original = baseline[sheet.name]
                offset = (
                    original.max_row
                    if any(c.value is not None for row in original for c in row)
                    else 0
                )
            elif source:
                verification.content = "unavailable"
                verification.warnings.append("Legacy template appended rows could not be compared.")
                continue
            for index, row in enumerate(sheet.rows, offset + 1):
                for column, value in enumerate(row, 1):
                    cell = formulas[sheet.name].cell(index, column)
                    if (
                        cell.coordinate not in sheet.cells
                        and cell.value != value
                        and not (cell.value is None and value == "")
                    ):
                        raise ValueError("Workbook readback differs from requested rows.")
        for address, expected in sheet.expected.items():
            if verification.calculation == "unavailable":
                continue
            if (actual := book[sheet.name][address].value) != expected:
                raise ValueError(
                    f"Calculated cell {sheet.name}!{address} is {_shown(actual)}, not the "
                    f"expected {_shown(expected)}."
                )


def _shown(value: Any) -> str:
    return repr(int(value) if isinstance(value, float) and value.is_integer() else value)
