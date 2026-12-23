"""Everything Atlas wrote for the user, as Documents lists it."""

import sqlite3
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from atlas.api import document_words
from atlas.api.contracts.briefs import Document, DocumentSummary
from atlas.api.contracts.teammates import PrimaryDeliveryLink
from atlas.store import (
    brief_sources,
    briefs,
    canvases,
    chat_areas,
    coordinator_reports,
    docs,
    document_reads,
    document_sources,
    document_summaries,
    primary_deliveries,
    published_files,
)
from atlas.work_areas import WorkArea

_DOCUMENT_ENDINGS = {
    *(".pdf", ".md", ".markdown", ".txt", ".csv", ".tsv", ".html", ".htm"),
    *(".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp"),
}
_DAYS = {"morning": 7, "pre": 7, "post": 7, "routine": 7, "atlas": 7, "document": 30}
_LISTED_SOURCES = 3


def listed(database: sqlite3.Connection, today: date, zone: tzinfo | None) -> list[DocumentSummary]:
    """Every document Documents lists on the user's `today`, newest first."""
    docs = [
        doc
        for doc in briefs.documents(database)
        if _brief_listed(doc, today, zone) and not _kept_back(database, doc)
    ]
    named = briefs.meeting_titles(database, [doc["id"] for doc in docs])
    deliveries = primary_deliveries.for_tasks(database, [str(doc["task_id"]) for doc in docs])
    written = [
        DocumentSummary.model_validate(
            {
                **(summary := briefs.summary(doc)),
                "title": _brief_heading(named, doc),
                "preview": document_words.card_line(summary["preview"]),
                **_sources(database, doc, zone, most=_LISTED_SOURCES),
                "primary_delivery": _primary_delivery_link(deliveries.get(str(doc["task_id"]))),
            }
        )
        for doc in docs
    ]
    made = [
        doc
        for doc in _made(database, zone)
        if date.fromisoformat(doc.for_date) > today - timedelta(days=_DAYS[doc.kind])
    ]
    return sorted([*written, *made], key=lambda doc: -doc.created_at)


def find(database: sqlite3.Connection, identity: str, zone: tzinfo | None) -> Document | None:
    """One document with its body (a file's is empty: the reader previews the file)."""
    doc = briefs.get(database, identity)
    if doc:
        delivery = primary_deliveries.find(database, str(doc["task_id"]))
        return (
            Document.model_validate(
                {
                    **doc,
                    "title": _brief_heading(briefs.meeting_titles(database, [identity]), doc),
                    **_sources(database, doc, zone),
                    "primary_delivery": _primary_delivery_link(delivery),
                }
            )
            if doc["body"]
            else None
        )
    found = _made(database, zone, file_id=identity)
    return Document.model_validate({**found[0].model_dump(), "body": ""}) if found else None


def read(database: sqlite3.Connection, identity: str, now: float, zone: tzinfo | None) -> float:
    """Stamp a document read, the first stamp kept; a chat document is read from when it was
    made. ValueError when there is no such document."""
    if briefs.get(database, identity):
        return briefs.read(database, identity, now)
    found = find(database, identity, zone)
    if found is None:
        raise ValueError("That document is unavailable.")
    if found.kind in ("routine", "atlas"):
        return document_reads.read(database, identity, now)
    assert found.read_at is not None
    return found.read_at


def _sources(
    database: sqlite3.Connection,
    doc: dict[str, Any],
    zone: tzinfo | None,
    most: int | None = None,
) -> dict[str, Any]:
    found = brief_sources.of_task(database, str(doc["task_id"]), zone)
    shown = found if most is None else found[:most]
    return {
        "sources": [{"title": s.title, "detail": s.detail} for s in shown],
        "more_sources": len(found) - len(shown),
    }


def _brief_heading(named: dict[str, str], doc: dict[str, Any]) -> str:
    return named.get(doc["id"], "").lstrip(" :") or str(doc["title"])


def _primary_delivery_link(
    delivery: primary_deliveries.PrimaryDelivery | None,
) -> PrimaryDeliveryLink | None:
    if delivery is None:
        return None
    return PrimaryDeliveryLink(
        teammate_id=delivery.teammate_id,
        session_id=delivery.session_id,
        message_id=delivery.message_id,
        delivered_at=delivery.delivered_at,
    )


def _kept_back(database: sqlite3.Connection, doc: dict[str, Any]) -> bool:
    return doc["kind"] == "pre" and coordinator_reports.dropped(database, str(doc["task_id"]))


def _brief_listed(doc: dict[str, Any], today: date, zone: tzinfo | None) -> bool:
    starts_at = doc.get("starts_at")
    if doc["kind"] in ("pre", "post") and starts_at:
        return _local(datetime.fromisoformat(starts_at), zone) + timedelta(days=1) >= today
    return date.fromisoformat(doc["for_date"]) > today - timedelta(days=_DAYS[doc["kind"]])


def _made(
    database: sqlite3.Connection, zone: tzinfo | None, file_id: str | None = None
) -> list[DocumentSummary]:
    sent = published_files.delivered(database)
    chat_rows = [
        made
        for made in published_files.made_in_chats(database, file_id, delivered_only=True)
        if _is_document(made.file)
    ]
    report_rows = [
        made
        for made in published_files.made_by_routines(database, file_id, delivered_only=True)
        if _is_document(made.file)
    ]
    own_rows = [
        made
        for made in published_files.made_by_atlas(database, file_id, delivered_only=True)
        if _is_document(made.file)
    ]
    areas = chat_areas.areas(
        database,
        (made.session_id for made in (*chat_rows, *report_rows, *own_rows) if made.session_id),
    )
    chats = [
        _document(
            database,
            made,
            "document",
            zone,
            read_at=sent.get(made.file.id) or made.file.created_at,
            area=areas.get(made.session_id) if made.session_id else None,
        )
        for made in chat_rows
    ]
    reports = [
        _document(
            database,
            made,
            "routine",
            zone,
            read_at=document_reads.read_at(database, made.file.id),
            area=areas.get(made.session_id) if made.session_id else None,
        )
        for made in report_rows
    ]
    own = [
        _document(
            database,
            made,
            "atlas",
            zone,
            read_at=document_reads.read_at(database, made.file.id),
            area=areas.get(made.session_id) if made.session_id else None,
        )
        for made in own_rows
    ]
    seen: set[str] = set()
    kept: list[DocumentSummary] = []
    for doc in sorted([*chats, *reports, *own], key=lambda doc: -doc.created_at):
        canvas = (
            canvases.of_file(database, doc.id)
            if published_files.is_canvas(doc.file_name or "")
            else None
        )
        if canvas and canvas.canvas_id in seen:
            continue
        if canvas:
            seen.add(canvas.canvas_id)
        kept.append(doc)
    return kept


def _document(
    database: sqlite3.Connection,
    made: published_files.Made,
    kind: str,
    zone: tzinfo | None,
    *,
    read_at: float | None,
    area: WorkArea | None,
) -> DocumentSummary:
    file = made.file
    inside = document_words.of_file(database, file)
    return DocumentSummary.model_validate(
        {
            "id": file.id,
            "kind": kind,
            "title": _own_title(database, file)
            or inside.title
            or published_files.title_of(file.name),
            "file_name": file.name,
            "page": document_words.is_page(file),
            "preview": document_words.card_line(
                document_summaries.of(database, file.id) or inside.sentence
            ),
            "for_date": _local(datetime.fromtimestamp(file.created_at, UTC), zone).isoformat(),
            "created_at": file.created_at,
            "task_id": made.run_task_id or file.task_id,
            "made_in": made.made_in,
            "read_at": read_at,
            "file_id": file.id,
            "routine_id": made.routine_id,
            "session_id": made.session_id,
            "area": area,
        }
    )


def _own_title(database: sqlite3.Connection, file: published_files.PublishedFile) -> str:
    if file.kind == "canvas":
        version = canvases.of_file(database, file.id)
        found_canvas = canvases.find(database, version.canvas_id) if version else None
        return found_canvas.title if found_canvas else ""
    if file.kind == "doc":
        doc_id = docs.of_file(database, file.id)
        found = docs.newest(database, doc_id) if doc_id else None
        return found.title if found else ""
    kept = document_sources.of(database, file.id) or {}
    return " ".join(str(kept.get("title") or "").split())


def _is_document(file: published_files.PublishedFile) -> bool:
    return file.kind == "canvas" or Path(file.name).suffix.lower() in _DOCUMENT_ENDINGS


def _local(moment: datetime, zone: tzinfo | None) -> date:
    return (moment.astimezone(zone) if zone else moment).date()
