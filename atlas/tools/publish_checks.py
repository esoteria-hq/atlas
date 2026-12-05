"""The checks every file Atlas publishes goes through, however it was made: an Office file or
PDF from the cloud computer is drawn, its pages looked at and its text read back, as
`WriteDocument`'s are, and a workbook recalculated; what failed or couldn't run leaves it
unfinished, said to the model so it fixes the file or tells the user (`documents.unfinished`;
docs/adr/2026-10-29-files-atlas-makes-stay-in-atlas.md)."""

import base64
from pathlib import PurePosixPath

from atlas.document_models import DocumentSpec, Verification
from atlas.integrations import document_runtime
from atlas.store import document_checks
from atlas.store.published_files import PublishedFile
from atlas.tools.cloud_computer_asks import or_stop
from atlas.tools.document_looks import inspect_images
from atlas.tools.registry import ToolContext

# The kinds of file the document worker can draw and read back.
CHECKED = frozenset({".pdf", ".docx", ".pptx", ".xlsx", ".doc", ".ppt", ".xls"})
_WORKBOOKS = frozenset({".xlsx", ".xls"})


async def check_published(
    context: ToolContext, file: PublishedFile, content: bytes
) -> Verification | None:
    """`file`'s checks, kept with it and its drawn preview: None for a kind with none to run. Raises
    Stopped. A check that can't run is `unavailable`, never passed."""
    suffix = PurePosixPath(file.name).suffix.lower()
    if suffix not in CHECKED:
        return None
    spec = DocumentSpec(name=file.name, mode="inspect", source={"name": file.name})
    try:
        result = await or_stop(context, document_runtime.generate(spec, content))
    except (ValueError, OSError) as error:
        checks = Verification(
            structure="unavailable",
            content="unavailable",
            layout="unavailable",
            calculation="unavailable" if suffix in _WORKBOOKS else "not_applicable",
            warnings=[f"Atlas couldn't check {file.name}: {error}"],
        )
        document_checks.save(context.database, file.id, checks.model_dump_json())
        return checks
    await or_stop(context, inspect_images(result, context, file.name))
    checks = result.verification
    try:
        preview = base64.b64decode(result.preview, validate=True) if result.preview else b""
        document_checks.save(context.database, file.id, checks.model_dump_json(), preview)
    except (OSError, ValueError) as error:
        # The checks stand without the drawn pages; the preview draws them when first asked.
        checks.warnings.append("Preview could not be retained: " + str(error))
        document_checks.save(context.database, file.id, checks.model_dump_json())
    return checks
