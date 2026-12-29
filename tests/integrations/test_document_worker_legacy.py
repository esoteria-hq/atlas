"""Editing a legacy Office file converts the legacy source once instead of re-converting modern
bytes under a legacy filename."""

from pathlib import Path

import pytest

from atlas.document_models import Block, DocumentSpec
from atlas.integrations import document_modern, document_office, document_worker


def test_editing_legacy_doc_converts_source_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initial_docx = document_modern.word(
        DocumentSpec(name="seed.docx", blocks=[Block(text="Draft memo")]), b""
    )
    legacy_source = b"fake-legacy-doc-bytes"
    conversions: list[tuple[str, str, bytes]] = []

    def fake_convert(source: Path, target: str, folder: Path) -> Path:
        raw = source.read_bytes()
        conversions.append((source.name, target, raw))
        out = folder / f"{source.stem}.{target}"
        if target == "docx":
            assert raw == legacy_source, "modern bytes must not be converted as legacy .doc"
            out.write_bytes(initial_docx)
        elif target == "doc":
            out.write_bytes(b"edited-doc:" + raw)
        else:
            raise AssertionError(f"unexpected conversion target: {target}")
        return out

    monkeypatch.setattr(document_office, "convert", fake_convert)

    spec = DocumentSpec(
        name="memo.doc",
        mode="edit",
        source={"name": "memo.doc"},
        replacements={"Draft": "Final"},
    )
    result = document_worker.build(spec, legacy_source, tmp_path)

    assert [(name, target) for name, target, _ in conversions] == [
        ("original.doc", "docx"),
        ("modern.docx", "doc"),
    ]
    assert result.startswith(b"edited-doc:")
    edited_docx = result.removeprefix(b"edited-doc:")
    words = document_modern.words(edited_docx, ".docx")
    assert "Final memo" in words
    assert "Draft" not in words
