"""Sync updated file metadata onto open pending `email.send` cards so drafts stay current."""

import json
import sqlite3
from typing import TypedDict, Unpack, cast

from atlas.store.approvals import JsonObject
from atlas.store.db import transaction

_ID_KEYS = ("published_id", "file_id", "message_file_id")


class _AttachmentUpdate(TypedDict):
    """Refreshed metadata for a file referenced by open pending email cards."""

    file_id: str
    new_name: str
    new_size: int
    new_digest: str
    now: float


def _matches_file(entry: JsonObject, file_id: str) -> bool:
    return any(entry.get(key) == file_id for key in _ID_KEYS)


def _refresh_entry(entry: JsonObject, update: _AttachmentUpdate) -> tuple[JsonObject, bool]:
    if _matches_file(entry, update["file_id"]):
        unchanged = (
            entry.get("name") == update["new_name"]
            and entry.get("size") == update["new_size"]
            and entry.get("digest") == update["new_digest"]
        )
        if unchanged:
            return entry, False
        refreshed: JsonObject = {
            **entry,
            "name": update["new_name"],
            "size": update["new_size"],
            "digest": update["new_digest"],
            "refreshed_at": update["now"],
        }
        if refreshed.get("drive_state") == "stale":
            refreshed["drive_state"] = "current"
        return refreshed, True
    nested = entry.get("of")
    if isinstance(nested, dict):
        updated_nested, changed = _refresh_entry(cast(JsonObject, nested), update)
        if changed:
            return {**entry, "of": updated_nested}, True
    return entry, False


def _refresh_payload(payload: JsonObject, update: _AttachmentUpdate) -> tuple[JsonObject, bool]:
    raw_attachments = payload.get("attachments")
    if not isinstance(raw_attachments, list):
        return payload, False
    updated_list: list[object] = []
    any_changed = False
    for raw in cast(list[object], raw_attachments):
        if not isinstance(raw, dict):
            updated_list.append(raw)
            continue
        entry, changed = _refresh_entry(cast(JsonObject, raw), update)
        updated_list.append(entry)
        any_changed = any_changed or changed
    if not any_changed:
        return payload, False
    return {**payload, "attachments": updated_list}, True


def refresh_pending_email_attachments(
    database: sqlite3.Connection, **update: Unpack[_AttachmentUpdate]
) -> list[str]:
    """Refresh matching attachment metadata on pending `email.send` cards and bump their
    `content_revision` via the `approval_versions` trigger. Returns the updated card ids."""
    if not update["file_id"]:
        return []
    updated_ids: list[str] = []
    with transaction(database):
        rows = database.execute(
            "SELECT id, payload, proposed_payload, content_revision FROM approvals"
            " WHERE status = 'pending' AND kind = 'email.send' ORDER BY created_at, rowid"
        ).fetchall()
        for card_id, raw_payload, raw_proposed, revision in rows:
            payload = cast(JsonObject, json.loads(raw_payload))
            next_payload, changed = _refresh_payload(payload, update)
            if not changed:
                continue
            next_proposed_json: str | None = raw_proposed
            if raw_proposed is not None:
                proposed = cast(JsonObject, json.loads(raw_proposed))
                refreshed_proposed, proposed_changed = _refresh_payload(proposed, update)
                if proposed_changed:
                    next_proposed_json = json.dumps(refreshed_proposed)
            changed_rows = database.execute(
                "UPDATE approvals SET payload = ?, proposed_payload = ?"
                " WHERE id = ? AND status = 'pending' AND content_revision = ?",
                (json.dumps(next_payload), next_proposed_json, card_id, revision),
            ).rowcount
            if changed_rows:
                updated_ids.append(str(card_id))
    return updated_ids
