"""Behavior tests for hash-keyed parsed-text document sidecars and parse-manifest.json."""

from pathlib import Path
from unittest.mock import patch

import pytest

from atlas import paths
from atlas.integrations import file_text
from atlas.store import parsed_sidecars
from atlas.tools import file_words
from tests.fakes.documents import joined, pdf_with


def test_extract_document_materializes_hash_keyed_sidecar_and_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    pdf_bytes = joined(
        pdf_with("Executive Summary: Northwind Q4 ARR reached $14.2M."),
        pdf_with("Pricing Appendix: Enterprise tier is $48 per seat annually."),
    )

    first = file_words.extract_document(pdf_bytes, file_text.PDF, name="northwind-q4.pdf")

    assert first.status == "complete"
    assert len(first.pages) == 2
    manifest = parsed_sidecars.read_manifest()
    assert len(manifest) == 1
    entry = next(iter(manifest.values()))
    assert entry["name"] == "northwind-q4.pdf"
    assert entry["kind"] == file_text.PDF
    assert entry["page_count"] == 2
    sidecar_txt = paths.parsed_docs_dir() / entry["text_file"]
    assert sidecar_txt.is_file()
    rendered = sidecar_txt.read_text(encoding="utf-8")
    assert "[Page 1]" in rendered
    assert "Northwind Q4 ARR reached $14.2M." in rendered
    assert "[Page 2]" in rendered
    assert "$48 per seat annually." in rendered

    with patch.object(
        file_text, "extract", side_effect=AssertionError("subprocess should not run on cache hit")
    ):
        second = file_words.extract_document(pdf_bytes, file_text.PDF, name="northwind-q4.pdf")

    assert second == first


def test_search_sidecars_finds_exact_page_and_line_without_full_dump(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    pdf_bytes = joined(
        pdf_with("Overview: Annual operating plan for 2026."),
        pdf_with("Clause 7.2: Renewal notice must arrive 45 days before term end."),
        pdf_with("Appendix: Office locations in Austin and Berlin."),
    )
    file_words.extract_document(pdf_bytes, file_text.PDF, name="renewal-terms.pdf")

    hits = parsed_sidecars.search_sidecars(r"45 days before term end")

    assert len(hits) == 1
    assert hits[0].name == "renewal-terms.pdf"
    assert hits[0].page == 2
    assert "Clause 7.2" in hits[0].line


def test_forget_all_removes_parsed_docs_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    pdf_bytes = pdf_with("Confidential board memo.")
    file_words.extract_document(pdf_bytes, file_text.PDF, name="memo.pdf")
    assert paths.parsed_docs_dir().is_dir()

    parsed_sidecars.forget_all()

    assert not paths.parsed_docs_dir().exists()
    assert parsed_sidecars.read_manifest() == {}
