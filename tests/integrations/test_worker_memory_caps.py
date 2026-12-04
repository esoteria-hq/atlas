"""A document worker's memory cap holds the same work on a machine of any size: what a program the
engine starts reserves doesn't grow with the machine's cores (ESO-298). Unbounded, numpy's
OpenBLAS, which the workbook, Word and slide readers load, reserved about 50 MB a core, so a worker
needed a 512 MB cap on 8 cores and 2 GB on 32; and LibreOffice's threads, one per core, each took a
malloc arena, so recalculating a workbook needed 0.9 GB on 8 cores and 1.5 GB on 32. Each test runs
under a cap its work fits in on any machine, which eight cores' reservations alone spend."""

import asyncio
import base64
import io
import shutil
import sys

import openpyxl
import pytest

from atlas import paths
from atlas.document_models import DocumentSpec, Sheet
from atlas.integrations import document_runtime
from atlas.integrations.file_text import DOCX, PPTX, XLSX, extract
from tests.fakes.documents import docx_with, pptx_with, xlsx_with

pytestmark = pytest.mark.skipif(
    sys.platform not in ("linux", "win32"), reason="the workers cap memory on Linux and Windows"
)


def _cap(memory_mb: int) -> None:
    paths.config_file().write_text(f"file_reading:\n  memory_mb: {memory_mb}\n")


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (xlsx_with({"Pipeline": [["Account", "Owner"], ["Northwind", "Priya Shah"]]}), XLSX),
        (docx_with("Northwind's owner is Priya Shah."), DOCX),
        (pptx_with("Northwind, owned by Priya Shah"), PPTX),
    ],
    ids=["workbook", "word", "deck"],
)
def test_a_file_is_read_under_a_cap_the_machines_cores_dont_spend(
    content: bytes, kind: str
) -> None:
    _cap(256)

    read = extract(content, kind)

    assert read.status == "complete", read.problem
    assert "Priya Shah" in read.text


def test_a_workbook_is_made_under_a_cap_the_machines_cores_dont_spend() -> None:
    _cap(256)

    made = asyncio.run(
        document_runtime.generate(
            DocumentSpec(
                name="pipeline.xlsx",
                sheets=[
                    Sheet(name="Pipeline", rows=[["Account", "Owner"], ["Northwind", "Priya"]])
                ],
            )
        )
    )

    assert (made.verification.structure, made.verification.content) == ("passed", "passed")
    sheet = openpyxl.load_workbook(io.BytesIO(base64.b64decode(made.content)))["Pipeline"]
    assert [[cell.value for cell in row] for row in sheet.iter_rows()] == [
        ["Account", "Owner"],
        ["Northwind", "Priya"],
    ]


@pytest.mark.skipif(
    shutil.which("soffice", path=paths.PROGRAMS) is None,
    reason="LibreOffice recalculates a workbook",
)
def test_a_workbooks_formulas_are_recalculated_under_a_cap_the_machines_cores_dont_spend() -> None:
    _cap(640)

    made = asyncio.run(
        document_runtime.generate(
            DocumentSpec(
                name="revenue.xlsx",
                sheets=[
                    Sheet(
                        name="Revenue",
                        rows=[["Price", "Seats", "Total"], [120, 3, "=A2*B2"]],
                        expected={"C2": 360},
                    )
                ],
            )
        )
    )

    assert made.verification.calculation == "passed", made.verification.warnings
    sheet = openpyxl.load_workbook(io.BytesIO(base64.b64decode(made.content)), data_only=True)
    assert sheet["Revenue"]["C2"].value == 360


def test_a_file_whose_reading_needs_more_than_the_cap_is_not_read() -> None:
    _cap(16)

    read = extract(docx_with("Northwind's owner is Priya Shah."), DOCX)

    assert (read.status, read.failure_kind) == ("failed", "retryable"), read.problem
