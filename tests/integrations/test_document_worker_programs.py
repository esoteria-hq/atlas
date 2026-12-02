"""The document worker finds LibreOffice and Poppler on the engine's own PATH, never the
environment's: the engine reads no environment variable but ATLAS_HOME and its secrets."""

import asyncio
import shutil

import pytest

from atlas.document_models import Block, DocumentSpec
from atlas.integrations import document_runtime


@pytest.mark.skipif(
    shutil.which("soffice") is None or shutil.which("pdftoppm") is None,
    reason="LibreOffice and Poppler render a Word file's pages",
)
def test_a_new_word_file_is_rendered_whatever_the_environments_path_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", "/nowhere")

    made = asyncio.run(
        document_runtime.generate(
            DocumentSpec(name="note.docx", title="Pilot notes", blocks=[Block(text="Friday.")])
        )
    )

    assert made.verification.warnings == []
    assert made.verification.pages == 1
