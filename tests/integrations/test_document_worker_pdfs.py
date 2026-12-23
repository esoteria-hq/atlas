"""The document worker looks at a PDF the user already has, and adds pages to it."""

from pathlib import Path

import pytest

from atlas.document_models import DocumentSpec
from atlas.integrations import document_worker
from atlas.integrations.document_pdf import pdf


def _short_filter_names(content: bytes) -> bytes:
    """`content` with its page's filters under the short names some statement makers write."""
    full, short = b"[ /ASCII85Decode /FlateDecode ]", b"[ /A85 /Fl ]"
    assert full in content
    return content.replace(full, short.ljust(len(full)))


@pytest.mark.parametrize(
    ("spec", "pages"),
    [
        (DocumentSpec(name="statement.pdf", mode="inspect"), 1),
        (
            DocumentSpec(
                name="statement.pdf", content="Paid on Friday.", source={"name": "statement.pdf"}
            ),
            2,
        ),
    ],
    ids=["looked at", "a page added"],
)
def test_a_statement_with_short_filter_names_still_opens(
    spec: DocumentSpec, pages: int, tmp_path: Path
) -> None:
    statement = _short_filter_names(pdf(DocumentSpec(name="a.pdf", content="Balance: $40.")))

    content = (
        statement if spec.mode == "inspect" else document_worker.build(spec, statement, tmp_path)
    )
    checked = document_worker.check(spec, content, tmp_path, statement)

    assert checked.verification.pages == pages
