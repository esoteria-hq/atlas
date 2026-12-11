"""Real headless document, rendering, calculation and binary-format deployment probes."""

import asyncio
import base64
import io

from openpyxl import load_workbook
from pypdf import PdfReader

from atlas.document_models import DocumentSpec
from atlas.integrations.document_runtime import generate
from atlas.skills.catalog import catalog


async def check() -> None:
    assert {s.name for s in catalog()} >= {"pdf", "docx", "xlsx", "pptx", "text"}
    word = None
    for suffix, body in [
        ("pdf", {"content": "Atlas runtime conformance"}),
        ("docx", {"content": "Atlas runtime conformance"}),
        ("pptx", {"slides": [{"title": "Atlas runtime conformance"}]}),
        (
            "xlsx",
            {
                "sheets": [
                    {"name": "Revenue", "rows": [[120, 3, "=A1*B1"]], "expected": {"C1": 360}}
                ]
            },
        ),
    ]:
        result = await generate(DocumentSpec.model_validate({"name": "probe." + suffix, **body}))
        assert result.images and result.preview, suffix + " did not render"
        assert result.verification.structure == result.verification.content == "passed"
        if suffix == "docx":
            word = base64.b64decode(result.content)
        if suffix == "xlsx":
            assert result.verification.calculation == "passed"
            assert (
                load_workbook(io.BytesIO(base64.b64decode(result.content)), data_only=True)[
                    "Revenue"
                ]["C1"].value
                == 360
            )
    assert word is not None
    converted = await generate(
        DocumentSpec(name="converted.pdf", mode="convert", source={"name": "original.docx"}), word
    )
    assert (
        "Atlas runtime conformance"
        in PdfReader(io.BytesIO(base64.b64decode(converted.content))).pages[0].extract_text()
    )
    for suffix, body in [
        ("doc", {"content": "Legacy document"}),
        ("xls", {"sheets": [{"name": "Sheet1", "rows": [[42]]}]}),
        ("ppt", {"slides": [{"title": "Legacy slides"}]}),
    ]:
        result = await generate(DocumentSpec.model_validate({"name": "legacy." + suffix, **body}))
        assert base64.b64decode(result.content).startswith(bytes.fromhex("d0cf11e0a1b11ae1")), (
            suffix
        )
        assert result.images, suffix + " did not render"
    print("Document generation, previews, recalculation and DOC/XLS/PPT conversion passed.")


if __name__ == "__main__":
    asyncio.run(check())
