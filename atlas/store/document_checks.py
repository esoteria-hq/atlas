"""Retained checks and bounded immutable PDF previews for Published file versions; a version
whose pages were drawn without being checked keeps `null` checks, which read as none."""

import hashlib
import json
import os
import shutil
import sqlite3
import stat
import uuid

from atlas import config, paths
from atlas.store import published_files
from atlas.store.db import transaction


def save(
    database: sqlite3.Connection, file_id: str, verification: str | None, preview: bytes = b""
) -> None:
    """Keep `file_id`'s checks (JSON) and its preview; None keeps a drawn preview unchecked."""
    verification = verification or "null"
    json.loads(verification)
    digest = hashlib.sha256(preview).hexdigest() if preview else None
    target = paths.published_dir() / f"{file_id}.{digest}.pdf"
    temporary = target.with_suffix("." + uuid.uuid4().hex + ".partial")
    created = False
    try:
        with transaction(database):
            if published_files.find(database, file_id) is None:
                raise ValueError("The published document no longer exists.")
            if preview:
                policy = config.cloud_capabilities()
                if not preview.startswith(b"%PDF-") or len(preview) > policy.file_bytes:
                    raise ValueError("Invalid or oversized document preview.")
                if not target.exists():
                    if published_files.used_bytes() + len(preview) > policy.published_bytes:
                        raise ValueError("Published storage cannot keep this preview.")
                    if shutil.disk_usage(target.parent).free - len(preview) < policy.free_bytes:
                        raise ValueError("Published storage is at its free-space reserve.")
                    with temporary.open("xb") as stream:
                        os.chmod(temporary, 0o600)
                        stream.write(preview)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, target)
                    created = True
            database.execute(
                "INSERT INTO document_checks VALUES (?,?,?) ON CONFLICT(file_id) DO UPDATE SET "
                "verification=excluded.verification,preview_digest=COALESCE(excluded.preview_digest,preview_digest)",
                (file_id, verification, digest),
            )
    except BaseException:
        if created:
            target.unlink(missing_ok=True)
        raise
    finally:
        temporary.unlink(missing_ok=True)


def read(database: sqlite3.Connection, file_id: str) -> str | None:
    row = database.execute(
        "SELECT verification FROM document_checks WHERE file_id=?", (file_id,)
    ).fetchone()
    return row[0] if row else None


def preview(database: sqlite3.Connection, file_id: str) -> tuple[bytes, str]:
    row = database.execute(
        "SELECT preview_digest FROM document_checks WHERE file_id=?", (file_id,)
    ).fetchone()
    if not row or not row[0]:
        raise ValueError("A rendered preview is unavailable. Download the original to open it.")
    target = paths.published_dir() / f"{file_id}.{row[0]}.pdf"
    # Accept the original preview path for retained files from an older release.
    if not target.exists():
        target = paths.published_dir() / (file_id + ".pdf")
    descriptor = os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("The retained preview is not a regular file.")
        content = stream.read(config.cloud_capabilities().file_bytes + 1)
    if hashlib.sha256(content).hexdigest() != row[0]:
        raise ValueError("The retained preview changed.")
    return content, row[0]
