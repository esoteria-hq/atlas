"""`doc.get` and `doc.save`: a Doc as its card opens it, and the user's edit saved as its next
version, refused when another save came since the version the edit was made from."""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from atlas.api.contracts.docs import (
    DocGetResult,
    DocParams,
    DocSaveParams,
    DocSaveResult,
    DocView,
)
from atlas.api.method_answers import rpc
from atlas.store import docs


class Accounts(Protocol):
    @property
    def clock(self) -> Callable[[], datetime]: ...


class Connection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> Accounts: ...


def _view(database: sqlite3.Connection, doc_id: str | None) -> DocView | None:
    found = docs.newest(database, doc_id) if doc_id else None
    if found is None:
        return None
    return DocView(
        doc_id=found.doc_id,
        title=found.title,
        version=found.version,
        body=found.body,
        by=found.by,
        updated_at=found.created_at,
    )


async def get(connection: Connection, params: DocParams) -> DocGetResult:
    return DocGetResult(
        doc=_view(connection.database, docs.of_file(connection.database, params.file_id))
    )


async def save(connection: Connection, params: DocSaveParams) -> DocSaveResult:
    database = connection.database
    doc_id = docs.of_file(database, params.file_id)
    if doc_id is None:
        return DocSaveResult(doc=None, refused="This Doc isn't kept any more.")
    try:
        docs.save(
            database,
            doc_id,
            body=params.body,
            by="user",
            after=params.version,
            now=connection.accounts.clock().timestamp(),
        )
    except docs.Moved:
        return DocSaveResult(
            doc=_view(database, doc_id),
            refused="Atlas changed this Doc while you were editing. Your words are still in the "
            "box: open its newest version and make your change again.",
        )
    docs.carry_to_files(database, doc_id)
    return DocSaveResult(doc=_view(database, doc_id), refused=None)


DOC_ANSWERS = (
    rpc("doc.get", get, "The Doc a file card names, at its newest version."),
    rpc(
        "doc.save",
        save,
        ("Save the user's edit as the Doc's next version; refused if it changed since."),
    ),
)
