"""Tests for OOXML Word `.docx` tracked changes and margin comments."""

from __future__ import annotations

import io
import zipfile
from typing import Any

import docx
import pytest
from defusedxml.ElementTree import fromstring as parse_xml

from atlas.integrations.docx_redlines import (
    CommentRecord,
    DocxComment,
    RedlineSummary,
    TrackedChangeRecord,
    TrackedReplacement,
    add_comments,
    apply_tracked_changes,
    read_tracked_changes,
)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
COMMENTS_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"
COMMENTS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"


def _make_sample_docx() -> bytes:
    document = docx.Document()
    p1 = document.add_paragraph()
    lead = p1.add_run("Payment terms are ")
    lead.bold = False
    target = p1.add_run("Net 30 days")
    target.bold = True
    target.italic = True
    p1.add_run(" from invoice date.")

    split = document.add_paragraph()
    split.add_run("Client: ")
    split.add_run("Acme ")
    split.add_run("Corp")
    split.add_run(" (California)")

    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Liability Cap"
    table.cell(0, 1).text = "$100,000"

    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def test_apply_tracked_changes_round_trips_and_opens_in_python_docx() -> None:
    source = _make_sample_docx()
    updated, summary = apply_tracked_changes(
        source,
        [
            TrackedReplacement(
                find="Net 30 days",
                replace_with="Net 45 days",
                comment="Extended per CFO approval.",
            ),
            TrackedReplacement(find="Acme Corp", replace_with="Acme Holdings LLC"),
            TrackedReplacement(find="$100,000", replace_with="$250,000"),
            TrackedReplacement(find="nonexistent phrase", replace_with="ignored"),
        ],
        author="Legal Review",
        timestamp_iso="2026-06-15T10:30:00Z",
    )

    assert summary == RedlineSummary(
        applied_replacements=3,
        added_comments=1,
        unmatched=("nonexistent phrase",),
    )

    reopened: Any = docx.Document(io.BytesIO(updated))
    assert len(reopened.paragraphs) == 2
    assert len(reopened.tables) == 1

    changes, comments = read_tracked_changes(updated)
    assert changes == [
        TrackedChangeRecord(
            kind="delete",
            author="Legal Review",
            date="2026-06-15T10:30:00Z",
            text="Net 30 days",
        ),
        TrackedChangeRecord(
            kind="insert",
            author="Legal Review",
            date="2026-06-15T10:30:00Z",
            text="Net 45 days",
        ),
        TrackedChangeRecord(
            kind="delete",
            author="Legal Review",
            date="2026-06-15T10:30:00Z",
            text="Acme Corp",
        ),
        TrackedChangeRecord(
            kind="insert",
            author="Legal Review",
            date="2026-06-15T10:30:00Z",
            text="Acme Holdings LLC",
        ),
        TrackedChangeRecord(
            kind="delete",
            author="Legal Review",
            date="2026-06-15T10:30:00Z",
            text="$100,000",
        ),
        TrackedChangeRecord(
            kind="insert",
            author="Legal Review",
            date="2026-06-15T10:30:00Z",
            text="$250,000",
        ),
    ]
    assert len(comments) == 1
    assert comments[0] == CommentRecord(
        id=comments[0].id,
        author="Legal Review",
        date="2026-06-15T10:30:00Z",
        text="Extended per CFO approval.",
    )


def test_tracked_changes_preserve_run_formatting_and_wire_ooxml_parts() -> None:
    source = _make_sample_docx()
    updated, _ = apply_tracked_changes(
        source,
        [
            TrackedReplacement(
                find="Net 30 days",
                replace_with="Net 45 days",
                comment="Confirm with finance.",
            )
        ],
        author="Atlas",
        timestamp_iso="2026-06-15T12:00:00Z",
    )

    with zipfile.ZipFile(io.BytesIO(updated), "r") as zf:
        names = set(zf.namelist())
        assert "word/comments.xml" in names
        doc_xml = parse_xml(zf.read("word/document.xml"))
        ct_xml = parse_xml(zf.read("[Content_Types].xml"))
        rels_xml = parse_xml(zf.read("word/_rels/document.xml.rels"))

    ins_nodes = list(doc_xml.iter(f"{{{W_NS}}}ins"))
    del_nodes = list(doc_xml.iter(f"{{{W_NS}}}del"))
    assert len(ins_nodes) == 1
    assert len(del_nodes) == 1
    assert ins_nodes[0].find(f".//{{{W_NS}}}rPr/{{{W_NS}}}b") is not None
    assert ins_nodes[0].find(f".//{{{W_NS}}}rPr/{{{W_NS}}}i") is not None
    assert del_nodes[0].find(f".//{{{W_NS}}}rPr/{{{W_NS}}}b") is not None

    starts = list(doc_xml.iter(f"{{{W_NS}}}commentRangeStart"))
    ends = list(doc_xml.iter(f"{{{W_NS}}}commentRangeEnd"))
    refs = list(doc_xml.iter(f"{{{W_NS}}}commentReference"))
    assert len(starts) == len(ends) == len(refs) == 1
    cid = starts[0].attrib[f"{{{W_NS}}}id"]
    assert ends[0].attrib[f"{{{W_NS}}}id"] == cid
    assert refs[0].attrib[f"{{{W_NS}}}id"] == cid

    overrides = [
        el.attrib
        for el in ct_xml.iter(f"{{{CT_NS}}}Override")
        if el.attrib.get("PartName") == "/word/comments.xml"
    ]
    assert len(overrides) == 1
    assert overrides[0]["ContentType"] == COMMENTS_CT

    comment_rels = [
        el.attrib
        for el in rels_xml.iter(f"{{{REL_NS}}}Relationship")
        if el.attrib.get("Type") == COMMENTS_REL
    ]
    assert len(comment_rels) == 1
    assert comment_rels[0]["Target"] == "comments.xml"


def test_add_comments_and_incremental_redlines_keep_unique_ids() -> None:
    source = _make_sample_docx()
    step1, summary1 = add_comments(
        source,
        [
            DocxComment(target_text="invoice date", text="Verify billing start.", author="Sam"),
            DocxComment(target_text="missing text", text="Won't match.", author="Sam"),
        ],
        timestamp_iso="2026-06-15T14:00:00Z",
    )
    assert summary1 == RedlineSummary(
        applied_replacements=0,
        added_comments=1,
        unmatched=("missing text",),
    )

    step2, summary2 = apply_tracked_changes(
        step1,
        [
            TrackedReplacement(
                find="California",
                replace_with="Delaware",
                comment="Updated jurisdiction.",
            )
        ],
        author="Atlas",
        timestamp_iso="2026-06-15T15:00:00Z",
    )
    assert summary2 == RedlineSummary(applied_replacements=1, added_comments=1, unmatched=())

    changes, comments = read_tracked_changes(step2)
    assert [(c.kind, c.text) for c in changes] == [("delete", "California"), ("insert", "Delaware")]
    assert len(comments) == 2
    assert len({c.id for c in comments}) == 2
    assert [c.author for c in comments] == ["Sam", "Atlas"]
    assert [c.text for c in comments] == ["Verify billing start.", "Updated jurisdiction."]

    with zipfile.ZipFile(io.BytesIO(step2), "r") as zf:
        ct_xml = parse_xml(zf.read("[Content_Types].xml"))
        rels_xml = parse_xml(zf.read("word/_rels/document.xml.rels"))
    assert (
        len(
            [
                el
                for el in ct_xml.iter(f"{{{CT_NS}}}Override")
                if el.attrib.get("PartName") == "/word/comments.xml"
            ]
        )
        == 1
    )
    assert (
        len(
            [
                el
                for el in rels_xml.iter(f"{{{REL_NS}}}Relationship")
                if el.attrib.get("Type") == COMMENTS_REL
            ]
        )
        == 1
    )


def test_deletion_only_and_pure_substring_replacement_never_loops() -> None:
    document = docx.Document()
    document.add_paragraph("Fee is $500 and another $500 applies.")
    buf = io.BytesIO()
    document.save(buf)

    updated, summary = apply_tracked_changes(
        buf.getvalue(),
        [
            TrackedReplacement(find="$500", replace_with="$5000"),
            TrackedReplacement(find="applies", replace_with=""),
        ],
        author="Atlas",
    )
    assert summary == RedlineSummary(applied_replacements=3, added_comments=0, unmatched=())

    changes, comments = read_tracked_changes(updated)
    assert comments == []
    assert [(c.kind, c.text) for c in changes] == [
        ("delete", "$500"),
        ("insert", "$5000"),
        ("delete", "$500"),
        ("insert", "$5000"),
        ("delete", "applies"),
    ]
    assert all(c.date == "" for c in changes)


def test_invalid_docx_raises_value_error() -> None:
    with pytest.raises(ValueError, match="valid .docx"):
        apply_tracked_changes(b"not a zip", [TrackedReplacement("a", "b")])
    with pytest.raises(ValueError, match="valid .docx"):
        read_tracked_changes(b"not a zip")


def test_multiline_comment_and_surrounding_spaces_preserved() -> None:
    document = docx.Document()
    document.add_paragraph("Notice period is 10 business days before renewal.")
    buf = io.BytesIO()
    document.save(buf)

    updated, summary = apply_tracked_changes(
        buf.getvalue(),
        [
            TrackedReplacement(
                find="10 business days",
                replace_with="30 calendar days",
                comment="Line one\nLine two",
            )
        ],
        author="Counsel",
        timestamp_iso="2026-07-01T09:00:00Z",
    )
    assert summary == RedlineSummary(applied_replacements=1, added_comments=1, unmatched=())

    with zipfile.ZipFile(io.BytesIO(updated), "r") as zf:
        doc_xml = parse_xml(zf.read("word/document.xml"))
    t_nodes = list(doc_xml.iter(f"{{{W_NS}}}t"))
    xml_space = "{http://www.w3.org/XML/1998/namespace}space"
    lead = next(el for el in t_nodes if el.text == "Notice period is ")
    tail = next(el for el in t_nodes if el.text == " before renewal.")
    assert lead.attrib.get(xml_space) == "preserve"
    assert tail.attrib.get(xml_space) == "preserve"

    changes, comments = read_tracked_changes(updated)
    assert [(c.kind, c.text) for c in changes] == [
        ("delete", "10 business days"),
        ("insert", "30 calendar days"),
    ]
    assert len(comments) == 1
    assert comments[0].text == "Line one\nLine two"
