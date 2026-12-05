"""Everything Atlas wrote for the user, as Documents lists it (`.scratch/documents/spec.md`): brief
editions, the documents Atlas made in the user's chats, the reports their routines made and the
documents work Atlas started on its own made (each with what its Subagents and the user's
discussions of its card made), and the Canvases among them, one list newest first, each for its
window. A file is listed only once it reached the user (`published_files.delivered`); a draft made
on the way is no document. A document that leaves the list is never deleted; it still opens."""

import sqlite3
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from atlas.api import document_words
from atlas.api.brief_execution import TITLES
from atlas.api.contracts.briefs import Document, DocumentSummary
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
    published_files,
)

# A file is a document when it is one of these: PDF, Office, Markdown or text (a CSV table too), or
# a web page; or when it is a Canvas. Pictures, media and other data files stay where they were
# made.
_DOCUMENT_ENDINGS = {
    *(".pdf", ".md", ".markdown", ".txt", ".csv", ".tsv", ".html", ".htm"),
    *(".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp"),
}
# How many days a kind is listed; a meeting's brief or write-up is listed until the day after its
# meeting instead.
_DAYS = {"morning": 7, "pre": 7, "post": 7, "routine": 7, "atlas": 7, "document": 30}
# How many of a brief's sources the list carries; the reader has them all.
_LISTED_SOURCES = 3


def listed(database: sqlite3.Connection, today: date, zone: tzinfo | None) -> list[DocumentSummary]:
    """Every document Documents lists on the user's `today`, newest first."""
    written = [
        DocumentSummary.model_validate(
            {
                **(summary := briefs.summary(doc)),
                "title": _brief_heading(doc),
                "preview": document_words.card_line(summary["preview"]),
                **_sources(database, doc, zone, most=_LISTED_SOURCES),
            }
        )
        for doc in briefs.documents(database)
        if _brief_listed(doc, today, zone) and not _kept_back(database, doc)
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
        return (
            Document.model_validate(
                {**doc, "title": _brief_heading(doc), **_sources(database, doc, zone)}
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
    """A brief's sources, at most `most` of them, and how many more there are."""
    found = brief_sources.of_task(database, str(doc["task_id"]), zone)
    shown = found if most is None else found[:most]
    return {
        "sources": [{"title": s.title, "detail": s.detail} for s in shown],
        "more_sources": len(found) - len(shown),
    }


def _brief_heading(doc: dict[str, Any]) -> str:
    """A brief's heading without the kind its card's top line already says: "Globex renewal call",
    not "Post-meeting brief: Globex renewal call". One that names nothing but its kind (a morning
    brief) keeps it, for the card to head by its day. The stored title is kept."""
    title = str(doc["title"])
    kind = TITLES.get(doc["kind"], "")
    rest = title[len(kind) :].lstrip(" :") if kind and title.startswith(kind + ":") else ""
    return rest or title


def _kept_back(database: sqlite3.Connection, doc: dict[str, Any]) -> bool:
    """A pre-meeting brief the Coordinator dropped, or whose run said it brings nothing new, is no
    document (live 2026-11-08 to 11-10 four dropped briefs of a daily catch-up stayed unread in
    Documents); one it hasn't decided on yet is listed, so a busy Coordinator never keeps a brief
    from the user before the meeting. It still opens from its meeting."""
    return doc["kind"] == "pre" and coordinator_reports.dropped(database, str(doc["task_id"]))


def _brief_listed(doc: dict[str, Any], today: date, zone: tzinfo | None) -> bool:
    starts_at = doc.get("starts_at")
    if doc["kind"] in ("pre", "post") and starts_at:
        return _local(datetime.fromisoformat(starts_at), zone) + timedelta(days=1) >= today
    return date.fromisoformat(doc["for_date"]) > today - timedelta(days=_DAYS[doc["kind"]])


def _made(
    database: sqlite3.Connection, zone: tzinfo | None, file_id: str | None = None
) -> list[DocumentSummary]:
    """The file documents that reached the user (`published_files.delivered`: never a draft
    made on the way), without a window, or just `file_id`: the chats' documents, read from when
    the chat sent them (the user asked for them and saw them come), and the routines' reports and
    Atlas's own work's documents, unread until opened; newest first, a Canvas once, at its newest
    version, wherever each version was made."""
    sent = published_files.delivered(database)
    chats = [
        _document(
            database, made, "document", zone, read_at=sent.get(made.file.id) or made.file.created_at
        )
        for made in published_files.made_in_chats(database, file_id, delivered_only=True)
        if _is_document(made.file)
    ]
    reports = [
        _document(
            database,
            made,
            "routine",
            zone,
            read_at=document_reads.read_at(database, made.file.id),
        )
        for made in published_files.made_by_routines(database, file_id, delivered_only=True)
        if _is_document(made.file)
    ]
    own = [
        _document(
            database, made, "atlas", zone, read_at=document_reads.read_at(database, made.file.id)
        )
        for made in published_files.made_by_atlas(database, file_id, delivered_only=True)
        if _is_document(made.file)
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
            # A routine's report, or a document of Atlas's own work, belongs to its run, whose
            # card Home shows instead of both.
            "task_id": made.run_task_id or file.task_id,
            "made_in": made.made_in,
            "read_at": read_at,
            "file_id": file.id,
            "routine_id": made.routine_id,
            "session_id": made.session_id,
            "area": chat_areas.area_of(database, made.session_id),
        }
    )


def _own_title(database: sqlite3.Connection, file: published_files.PublishedFile) -> str:
    """The title Atlas gave the file it made: a Doc's or a Canvas's as it is now, or the one
    WriteDocument printed on it."""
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
