"""What work Atlas started itself is told when it would add a second Open item beside one it
should write onto (`open_items.add`): an open item citing one of its sources, or one other work
made or changed since it started."""

import sqlite3

from atlas.store import open_items as document
from atlas.store import open_items_file
from atlas.tools.registry import JsonObject


def found_first(database: sqlite3.Connection, shared: document.SharesASource, now: float) -> str:
    """The refusal of a second item: each open item citing one of its sources, as it reads now,
    to write onto, and how to add it anyway when it is really another thing."""
    found = [
        f"Item {item.id} cites {'; '.join(shown(ref) for ref in refs)}. It is at version "
        f"{item.revision} and reads:\n\n{open_items_file.block_of(database, item.id, now=now)}"
        for item, refs in shared.found
    ]
    ids = ", ".join(f'"{item.id}"' for item, _ in shared.found)
    return (
        "Nothing was added: an open item already cites a source of this one, so it is likely the "
        "same thing.\n\n" + "\n\n".join(found) + "\nWrite what you found onto the item it's about, "
        "with its id and version. Only if yours is really another thing, write the new block again "
        f"with separate_from: [{ids}]."
    )


def made_meanwhile(
    database: sqlite3.Connection, meanwhile: document.MadeMeanwhile, now: float
) -> str:
    """The refusal of a new item while other work made or changed open ones since this work
    started: each as it reads now, to write onto when it is the same thing, and how to add the
    new one when it isn't. Its result names no item, so this run waits for no one until it
    writes onto one."""
    found = [
        f"Item {item.id} is at version {item.revision} and reads:\n\n"
        f"{open_items_file.block_of(database, item.id, now=now)}"
        for item in meanwhile.found
    ]
    ids = ", ".join(f'"{item.id}"' for item in meanwhile.found)
    return (
        "Nothing was added: other work of Atlas made or changed these open items since this work "
        "started, so one may be the same thing as yours.\n\n" + "\n\n".join(found) + "\nIf yours "
        "is one of them, write what you found onto it, with its id and version. Only if yours is "
        f"really another thing, write the new block again with separate_from: [{ids}]."
    )


def shown(ref: JsonObject) -> str:
    """A source as the block shows it (`open_items_file.shown_source`)."""
    source, connection, resource = key(ref)
    return open_items_file.shown_source(
        {"source": source, "connection_id": connection, "resource": resource}
    )


def key(ref: JsonObject) -> tuple[str, str, str]:
    return (str(ref.get("source")), str(ref.get("connection_id")), str(ref.get("resource")))
