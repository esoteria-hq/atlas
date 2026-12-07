"""A file Atlas made that is in the user's Drive, as an email attaches it."""

import hashlib

from atlas.connections import drive_reading
from atlas.connections.file_sources import Refused
from atlas.connections.reach import Using
from atlas.store import published_files
from atlas.store.approvals import JsonObject


async def as_attached(using: Using, entry: JsonObject) -> JsonObject:
    """Raises Refused when Atlas no longer keeps the version it would attach."""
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
