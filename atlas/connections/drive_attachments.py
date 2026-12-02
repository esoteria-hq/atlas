"""A file Atlas made that is in the rep's Drive, as an email attaches it: the Office file it is now
in the Drive (`drive_reading.office_file`, Download's read), read once when the card is made and
kept as a hidden version of the published file (`copy_of`), so the card opens, and Send attaches,
exactly the bytes the rep reviewed whatever they change after. A Drive that can't be read leaves
the version Atlas made attached, its entry marked `stale` or `removed` for the card to say so.
Attaching only reads the Drive file; it never shares it
(.scratch/drive-files/spec.md, "Email attachments")."""

import hashlib

from atlas.connections import drive_reading
from atlas.connections.file_sources import Refused
from atlas.connections.reach import Using
from atlas.store import published_files
from atlas.store.approvals import JsonObject


async def as_attached(using: Using, entry: JsonObject) -> JsonObject:
    """`entry`, a file file sources pinned, as an email attaches it: a published file with a Drive
    file pinned to its version now, with that read's `drive_state`; any other file as it is.
    Raises Refused when Atlas no longer keeps the version it would attach."""
    if entry.get("source") != "published":
        return entry
    file = published_files.find(using.database, str(entry["published_id"]))
    if file is None:
        return entry
    try:
        version = await drive_reading.office_file(using, file)
    except (OSError, ValueError) as error:
        raise Refused(f"{file.name} can't be read: Atlas no longer keeps it whole.") from error
    if version.state is None:
        return entry
    if version.state != "current":
        return {**entry, "drive_state": version.state}
    digest = hashlib.sha256(version.content).hexdigest()
    try:
        kept = published_files.publish(
            using.database,
            task_id=file.task_id,
            session_id=file.session_id,
            name=version.name,
            content=version.content,
            digest=digest,
            now=using.clock().timestamp(),
            copy_of=file.id,
        )
    except ValueError as error:
        raise Refused(f"{file.name} as it is in the Drive now couldn't be kept: {error}") from error
    return {
        **entry,
        "published_id": kept.id,
        "name": version.name,
        "size": kept.size,
        "media_type": version.media_type,
        "digest": kept.digest,
        "drive_state": "current",
    }
