"""The one line Atlas wrote on what a file says when it saved it (WriteDocument, WriteDoc,
PublishFile's `summary`), kept beside the file for its Documents card
(.scratch/home-today-output/issues/04). A file saved without one keeps none."""

import sqlite3


def keep(database: sqlite3.Connection, file_id: str, summary: str | None) -> None:
    """Keep `summary` for the file; an empty one keeps nothing."""
    said = " ".join((summary or "").split())
    if said:
        database.execute(
            "INSERT OR REPLACE INTO document_summaries(file_id,summary) VALUES(?,?)",
            (file_id, said),
        )


def of(database: sqlite3.Connection, file_id: str) -> str:
    row = database.execute(
        "SELECT summary FROM document_summaries WHERE file_id=?", (file_id,)
    ).fetchone()
    return str(row[0]) if row else ""
