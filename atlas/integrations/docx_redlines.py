"""Pure OOXML Word `.docx` tracked changes (`w:ins`/`w:del`) and margin comments."""

from __future__ import annotations

import copy
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from defusedxml.ElementTree import fromstring as _parse_xml

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML_NS = "http://www.w3.org/XML/1998/namespace"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

_DOCUMENT_PART = "word/document.xml"
_COMMENTS_PART = "word/comments.xml"
_CONTENT_TYPES_PART = "[Content_Types].xml"
_DOCUMENT_RELS_PART = "word/_rels/document.xml.rels"
_COMMENTS_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"
)
_COMMENTS_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments"
_RID_PATTERN = re.compile(r"^rId(\d+)$")

_WORD_NAMESPACES: tuple[tuple[str, str], ...] = (
    ("w", W_NS),
    ("r", R_NS),
    ("mc", "http://schemas.openxmlformats.org/markup-compatibility/2006"),
    ("w14", "http://schemas.microsoft.com/office/word/2010/wordml"),
    ("w15", "http://schemas.microsoft.com/office/word/2012/wordml"),
    ("wp", "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"),
    ("a", "http://schemas.openxmlformats.org/drawingml/2006/main"),
    ("pic", "http://schemas.openxmlformats.org/drawingml/2006/picture"),
    ("v", "urn:schemas-microsoft-com:vml"),
    ("o", "urn:schemas-microsoft-com:office:office"),
    ("m", "http://schemas.openxmlformats.org/officeDocument/2006/math"),
    ("wpc", "http://schemas.microsoft.com/office/word/2010/wordprocessingCanvas"),
    ("wpg", "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"),
    ("wps", "http://schemas.microsoft.com/office/word/2010/wordprocessingShape"),
)
for _prefix, _uri in _WORD_NAMESPACES:
    ET.register_namespace(_prefix, _uri)


@dataclass(frozen=True)
class TrackedReplacement:
    find: str
    replace_with: str
    comment: str | None = None


@dataclass(frozen=True)
class DocxComment:
    target_text: str
    text: str
    author: str = "Atlas"


@dataclass(frozen=True)
class RedlineSummary:
    applied_replacements: int
    added_comments: int
    unmatched: tuple[str, ...]


@dataclass(frozen=True)
class TrackedChangeRecord:
    kind: Literal["insert", "delete"]
    author: str
    date: str
    text: str


@dataclass(frozen=True)
class CommentRecord:
    id: str
    author: str
    date: str
    text: str


@dataclass
class _IdAllocator:
    next_id: int

    def take(self) -> str:
        value = self.next_id
        self.next_id += 1
        return str(value)


@dataclass(frozen=True)
class _PendingComment:
    comment_id: str
    author: str
    date: str | None
    text: str


@dataclass(frozen=True)
class _RunSpan:
    index: int
    element: ET.Element
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class _MatchSlice:
    first_index: int
    last_index: int
    first_run: ET.Element
    last_run: ET.Element
    prefix: str
    suffix: str
    matched_text: str


@dataclass
class _EditContext:
    author: str
    timestamp_iso: str | None
    ids: _IdAllocator
    comments: list[_PendingComment]


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _xml_root(data: bytes) -> ET.Element:
    return _parse_xml(data)


def _open_docx(docx_bytes: bytes) -> dict[str, bytes]:
    try:
        with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}
    except (zipfile.BadZipFile, OSError) as error:
        raise ValueError("Input is not a valid .docx archive.") from error
    if _DOCUMENT_PART not in entries:
        raise ValueError("Input is not a valid .docx archive: missing word/document.xml.")
    return entries


def _write_docx(entries: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return out.getvalue()


def _max_word_id(roots: Sequence[ET.Element]) -> int:
    highest = -1
    id_attr = _w("id")
    for root in roots:
        for element in root.iter():
            raw = element.attrib.get(id_attr)
            if raw is not None and raw.isdigit():
                highest = max(highest, int(raw))
    return highest


def _plain_run_text(run: ET.Element) -> str | None:
    parts: list[str] = []
    has_text = False
    for child in run:
        if child.tag == _w("rPr"):
            continue
        if child.tag == _w("t"):
            has_text = True
            parts.append(child.text or "")
            continue
        return None
    return "".join(parts) if has_text else None


def _text_run_groups(paragraph: ET.Element) -> list[list[_RunSpan]]:
    groups: list[list[_RunSpan]] = []
    current: list[_RunSpan] = []
    offset = 0
    for idx, child in enumerate(list(paragraph)):
        run_text = _plain_run_text(child) if child.tag == _w("r") else None
        if run_text is None:
            if current:
                groups.append(current)
                current = []
                offset = 0
            continue
        end = offset + len(run_text)
        current.append(_RunSpan(idx, child, run_text, offset, end))
        offset = end
    if current:
        groups.append(current)
    return groups


def _find_match(paragraph: ET.Element, needle: str) -> _MatchSlice | None:
    for group in _text_run_groups(paragraph):
        joined = "".join(span.text for span in group)
        pos = joined.find(needle)
        if pos == -1:
            continue
        end = pos + len(needle)
        overlapped = [span for span in group if span.end > pos and span.start < end]
        first, last = overlapped[0], overlapped[-1]
        prefix = first.text[: pos - first.start]
        suffix = last.text[end - last.start :]
        return _MatchSlice(
            first_index=first.index,
            last_index=last.index,
            first_run=first.element,
            last_run=last.element,
            prefix=prefix,
            suffix=suffix,
            matched_text=needle,
        )
    return None


def _clone_rpr(run: ET.Element) -> ET.Element | None:
    rpr = run.find(_w("rPr"))
    return copy.deepcopy(rpr) if rpr is not None else None


def _make_run(text: str, rpr: ET.Element | None, *, deleted: bool = False) -> ET.Element:
    run = ET.Element(_w("r"))
    if rpr is not None:
        run.append(copy.deepcopy(rpr))
    leaf = ET.SubElement(run, _w("delText") if deleted else _w("t"))
    leaf.text = text
    if text != text.strip() or "\n" in text or "\t" in text:
        leaf.attrib[f"{{{XML_NS}}}space"] = "preserve"
    return run


def _change_element(
    tag: Literal["ins", "del"], ctx: _EditContext, text: str, rpr: ET.Element | None
) -> ET.Element:
    attrs = {_w("id"): ctx.ids.take(), _w("author"): ctx.author}
    if ctx.timestamp_iso is not None:
        attrs[_w("date")] = ctx.timestamp_iso
    wrapper = ET.Element(_w(tag), attrs)
    wrapper.append(_make_run(text, rpr, deleted=tag == "del"))
    return wrapper


def _comment_reference_run(comment_id: str) -> ET.Element:
    run = ET.Element(_w("r"))
    rpr = ET.SubElement(run, _w("rPr"))
    ET.SubElement(rpr, _w("rStyle"), {_w("val"): "CommentReference"})
    ET.SubElement(run, _w("commentReference"), {_w("id"): comment_id})
    return run


def _build_replacement_nodes(
    matched: _MatchSlice, replacement: TrackedReplacement, ctx: _EditContext
) -> list[ET.Element]:
    first_rpr = _clone_rpr(matched.first_run)
    last_rpr = _clone_rpr(matched.last_run)
    nodes: list[ET.Element] = []
    if matched.prefix:
        nodes.append(_make_run(matched.prefix, first_rpr))
    comment_id: str | None = None
    if replacement.comment is not None:
        comment_id = ctx.ids.take()
        ctx.comments.append(
            _PendingComment(comment_id, ctx.author, ctx.timestamp_iso, replacement.comment)
        )
        nodes.append(ET.Element(_w("commentRangeStart"), {_w("id"): comment_id}))
    if replacement.find:
        nodes.append(_change_element("del", ctx, replacement.find, first_rpr))
    if replacement.replace_with:
        nodes.append(_change_element("ins", ctx, replacement.replace_with, first_rpr))
    if comment_id is not None:
        nodes.append(ET.Element(_w("commentRangeEnd"), {_w("id"): comment_id}))
        nodes.append(_comment_reference_run(comment_id))
    if matched.suffix:
        nodes.append(_make_run(matched.suffix, last_rpr))
    return nodes


def _replace_in_paragraph(
    paragraph: ET.Element, replacement: TrackedReplacement, ctx: _EditContext
) -> int:
    applied = 0
    while (matched := _find_match(paragraph, replacement.find)) is not None:
        nodes = _build_replacement_nodes(matched, replacement, ctx)
        paragraph[matched.first_index : matched.last_index + 1] = nodes
        applied += 1
    return applied


def _attach_comment_in_paragraph(
    paragraph: ET.Element, comment: DocxComment, ctx: _EditContext
) -> bool:
    matched = _find_match(paragraph, comment.target_text)
    if matched is None:
        return False
    first_rpr = _clone_rpr(matched.first_run)
    last_rpr = _clone_rpr(matched.last_run)
    comment_id = ctx.ids.take()
    ctx.comments.append(
        _PendingComment(comment_id, comment.author, ctx.timestamp_iso, comment.text)
    )
    nodes: list[ET.Element] = []
    if matched.prefix:
        nodes.append(_make_run(matched.prefix, first_rpr))
    nodes.append(ET.Element(_w("commentRangeStart"), {_w("id"): comment_id}))
    nodes.append(_make_run(matched.matched_text, first_rpr))
    nodes.append(ET.Element(_w("commentRangeEnd"), {_w("id"): comment_id}))
    nodes.append(_comment_reference_run(comment_id))
    if matched.suffix:
        nodes.append(_make_run(matched.suffix, last_rpr))
    paragraph[matched.first_index : matched.last_index + 1] = nodes
    return True


def _append_comments_xml(entries: dict[str, bytes], pending: Sequence[_PendingComment]) -> None:
    if _COMMENTS_PART in entries:
        root = _xml_root(entries[_COMMENTS_PART])
    else:
        root = ET.Element(_w("comments"))
    for item in pending:
        attrs = {_w("id"): item.comment_id, _w("author"): item.author}
        if item.date is not None:
            attrs[_w("date")] = item.date
        comment_el = ET.SubElement(root, _w("comment"), attrs)
        lines = item.text.split("\n") or [""]
        for line in lines:
            para = ET.SubElement(comment_el, _w("p"))
            para.append(_make_run(line, None))
    entries[_COMMENTS_PART] = ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _serialize_default_ns(root: ET.Element, ns_uri: str) -> bytes:
    """Serialize a single-namespace OOXML part with a clean default `xmlns` declaration."""
    cloned = copy.deepcopy(root)
    prefix = f"{{{ns_uri}}}"
    for element in cloned.iter():
        if element.tag.startswith(prefix):
            element.tag = element.tag[len(prefix) :]
    cloned.attrib["xmlns"] = ns_uri
    return ET.tostring(cloned, encoding="utf-8", xml_declaration=True)


def _ensure_comments_content_type(entries: dict[str, bytes]) -> None:
    if _CONTENT_TYPES_PART not in entries:
        return
    root = _xml_root(entries[_CONTENT_TYPES_PART])
    has_override = any(
        el.attrib.get("PartName") == "/word/comments.xml"
        for el in root.iter(f"{{{CT_NS}}}Override")
    )
    if not has_override:
        ET.SubElement(
            root,
            f"{{{CT_NS}}}Override",
            {"PartName": "/word/comments.xml", "ContentType": _COMMENTS_CONTENT_TYPE},
        )
    entries[_CONTENT_TYPES_PART] = _serialize_default_ns(root, CT_NS)


def _next_relationship_id(root: ET.Element) -> str:
    highest = 0
    for rel in root.iter(f"{{{PKG_REL_NS}}}Relationship"):
        found = _RID_PATTERN.match(rel.attrib.get("Id", ""))
        if found:
            highest = max(highest, int(found.group(1)))
    return f"rId{highest + 1}"


def _ensure_comments_relationship(entries: dict[str, bytes]) -> None:
    if _DOCUMENT_RELS_PART in entries:
        root = _xml_root(entries[_DOCUMENT_RELS_PART])
    else:
        root = ET.Element(f"{{{PKG_REL_NS}}}Relationships")
    has_rel = any(
        el.attrib.get("Type") == _COMMENTS_REL_TYPE
        for el in root.iter(f"{{{PKG_REL_NS}}}Relationship")
    )
    if not has_rel:
        ET.SubElement(
            root,
            f"{{{PKG_REL_NS}}}Relationship",
            {
                "Id": _next_relationship_id(root),
                "Type": _COMMENTS_REL_TYPE,
                "Target": "comments.xml",
            },
        )
    entries[_DOCUMENT_RELS_PART] = _serialize_default_ns(root, PKG_REL_NS)


def _wire_comments(entries: dict[str, bytes], pending: Sequence[_PendingComment]) -> None:
    if not pending:
        return
    _append_comments_xml(entries, pending)
    _ensure_comments_content_type(entries)
    _ensure_comments_relationship(entries)


def _init_edit(
    docx_bytes: bytes, author: str, timestamp_iso: str | None
) -> tuple[dict[str, bytes], ET.Element, _EditContext]:
    entries = _open_docx(docx_bytes)
    doc_root = _xml_root(entries[_DOCUMENT_PART])
    existing_roots = [doc_root]
    if _COMMENTS_PART in entries:
        existing_roots.append(_xml_root(entries[_COMMENTS_PART]))
    ctx = _EditContext(
        author=author,
        timestamp_iso=timestamp_iso,
        ids=_IdAllocator(_max_word_id(existing_roots) + 1),
        comments=[],
    )
    return entries, doc_root, ctx


def apply_tracked_changes(
    docx_bytes: bytes,
    replacements: Sequence[TrackedReplacement],
    *,
    author: str = "Atlas",
    timestamp_iso: str | None = None,
) -> tuple[bytes, RedlineSummary]:
    """Apply OOXML tracked replacements (`w:del` + `w:ins`) and optional margin comments."""
    entries, doc_root, ctx = _init_edit(docx_bytes, author, timestamp_iso)
    paragraphs = list(doc_root.iter(_w("p")))
    applied_total = 0
    unmatched: list[str] = []
    for item in replacements:
        if not item.find:
            unmatched.append(item.find)
            continue
        hits = sum(_replace_in_paragraph(para, item, ctx) for para in paragraphs)
        if hits == 0:
            unmatched.append(item.find)
        else:
            applied_total += hits
    entries[_DOCUMENT_PART] = ET.tostring(doc_root, encoding="utf-8", xml_declaration=True)
    _wire_comments(entries, ctx.comments)
    summary = RedlineSummary(
        applied_replacements=applied_total,
        added_comments=len(ctx.comments),
        unmatched=tuple(unmatched),
    )
    return _write_docx(entries), summary


def add_comments(
    docx_bytes: bytes,
    comments: Sequence[DocxComment],
    *,
    timestamp_iso: str | None = None,
) -> tuple[bytes, RedlineSummary]:
    """Attach OOXML margin comments anchored to matching text spans in `word/document.xml`."""
    entries, doc_root, ctx = _init_edit(docx_bytes, "Atlas", timestamp_iso)
    paragraphs = list(doc_root.iter(_w("p")))
    unmatched = tuple(
        item.target_text
        for item in comments
        if not item.target_text
        or not any(_attach_comment_in_paragraph(para, item, ctx) for para in paragraphs)
    )
    entries[_DOCUMENT_PART] = ET.tostring(doc_root, encoding="utf-8", xml_declaration=True)
    _wire_comments(entries, ctx.comments)
    summary = RedlineSummary(
        applied_replacements=0,
        added_comments=len(ctx.comments),
        unmatched=unmatched,
    )
    return _write_docx(entries), summary


def _comment_text(comment_el: ET.Element) -> str:
    paragraphs = list(comment_el.iter(_w("p")))
    if not paragraphs:
        return "".join(t.text or "" for t in comment_el.iter(_w("t")))
    return "\n".join("".join(t.text or "" for t in para.iter(_w("t"))) for para in paragraphs)


def read_tracked_changes(
    docx_bytes: bytes,
) -> tuple[list[TrackedChangeRecord], list[CommentRecord]]:
    """Read OOXML tracked changes (`w:ins`/`w:del`) and comments from a `.docx` archive."""
    entries = _open_docx(docx_bytes)
    doc_root = _xml_root(entries[_DOCUMENT_PART])
    changes: list[TrackedChangeRecord] = []
    for element in doc_root.iter():
        if element.tag == _w("ins"):
            text = "".join(t.text or "" for t in element.iter(_w("t")))
            changes.append(
                TrackedChangeRecord(
                    kind="insert",
                    author=element.attrib.get(_w("author"), ""),
                    date=element.attrib.get(_w("date"), ""),
                    text=text,
                )
            )
        elif element.tag == _w("del"):
            text = "".join(t.text or "" for t in element.iter(_w("delText")))
            changes.append(
                TrackedChangeRecord(
                    kind="delete",
                    author=element.attrib.get(_w("author"), ""),
                    date=element.attrib.get(_w("date"), ""),
                    text=text,
                )
            )
    comments: list[CommentRecord] = []
    if _COMMENTS_PART in entries:
        comments_root = _xml_root(entries[_COMMENTS_PART])
        comments = [
            CommentRecord(
                id=el.attrib.get(_w("id"), ""),
                author=el.attrib.get(_w("author"), ""),
                date=el.attrib.get(_w("date"), ""),
                text=_comment_text(el),
            )
            for el in comments_root.iter(_w("comment"))
        ]
    return changes, comments
