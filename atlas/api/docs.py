"""`doc.get`, `doc.save`, `doc.versions` and `doc.diff`: a Doc as its card opens it, its version
history and diffs, and the user's edit saved as its next version."""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from atlas.api.contracts.docs import (
    DocDiffParams,
    DocDiffResult,
    DocGetParams,
    DocGetResult,
    DocParams,
    DocSaveParams,
    DocSaveResult,
    DocVersionEntry,
    DocVersionsResult,
    DocView,
)
from atlas.api.method_answers import rpc
from atlas.api.version_diff import diff_versions
from atlas.store import docs


class Accounts(Protocol):
    @property
    def clock(self) -> Callable[[], datetime]: ...


class Connection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> Accounts: ...


def _view(
    database: sqlite3.Connection, doc_id: str | None, *, version: int | None = None
) -> DocView | None:
    if not doc_id:
        return None
    found = (
        docs.newest(database, doc_id)
        if version is None
        else docs.version(database, doc_id, version)
    )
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


async def get(connection: Connection, params: DocGetParams) -> DocGetResult:
    return DocGetResult(
        doc=_view(
            connection.database,
            docs.of_file(connection.database, params.file_id),
            version=params.version,
        )
    )


async def versions(connection: Connection, params: DocParams) -> DocVersionsResult:
    doc_id = docs.of_file(connection.database, params.file_id)
    if doc_id is None:
        return DocVersionsResult(doc_id=None, versions=[])
    history = docs.versions(connection.database, doc_id)
    return DocVersionsResult(
        doc_id=doc_id,
        versions=[
            DocVersionEntry(version=item.version, by=item.by, updated_at=item.created_at)
            for item in history
        ],
    )


async def diff(connection: Connection, params: DocDiffParams) -> DocDiffResult:
    doc_id = docs.of_file(connection.database, params.file_id)
    if doc_id is None:
        return DocDiffResult(diff=None)
    before = docs.version(connection.database, doc_id, params.from_version)
    after = docs.version(connection.database, doc_id, params.to_version)
    if before is None or after is None:
        return DocDiffResult(diff=None)
    return DocDiffResult(
        diff=diff_versions(
            before.body,
            after.body,
            from_version=before.version,
            to_version=after.version,
        )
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
    rpc("doc.get", get, "The Doc a file card names, at its newest or requested version."),
    rpc("doc.versions", versions, "Every saved version of the Doc a file card names."),
    rpc("doc.diff", diff, "Bounded unified diff between two saved versions of a Doc."),
    rpc(
        "doc.save",
        save,
        ("Save the user's edit as the Doc's next version; refused if it changed since."),
    ),
)
