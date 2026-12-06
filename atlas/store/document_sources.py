"""The structured content each file Atlas made was built from, kept beside it."""

import json
import sqlite3
from typing import Any


def keep(database: sqlite3.Connection, file_id: str, spec: dict[str, Any]) -> None:
    database.execute(
        "INSERT OR REPLACE INTO document_sources(file_id,spec_json) VALUES(?,?)",
        (file_id, json.dumps(spec, ensure_ascii=False)),
    )


def of(database: sqlite3.Connection, file_id: str) -> dict[str, Any] | None:
    row = database.execute(
        "SELECT spec_json FROM document_sources WHERE file_id=?", (file_id,)
    ).fetchone()
    return json.loads(row[0]) if row else None


def storyboards(database: sqlite3.Connection) -> set[str]:
    rows = database.execute(
        "SELECT file_id FROM document_sources WHERE json_extract(spec_json,'$.storyboard')"
    )
    return {str(row[0]) for row in rows}
