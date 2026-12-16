"""Outlook bulk mail operations over Microsoft Graph `$batch`, raw RFC 822 `.eml` export, and
OData `$filter` fallback clauses for unindexed or historical mailboxes."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, tzinfo
from typing import Any, Literal, cast

import httpx

from atlas.integrations.errors import provider_error
from atlas.integrations.mail_types import SearchFields
from atlas.integrations.microsoft import GRAPH
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]
type BulkMailOp = Literal["archive", "move", "delete", "flag", "unflag", "mark_read", "mark_unread"]

GRAPH_BATCH_LIMIT = 20

_STATIC_OPS: dict[str, tuple[str, str, Json | None]] = {
    "archive": ("POST", "/move", {"destinationId": "archive"}),
    "delete": ("DELETE", "", None),
    "flag": ("PATCH", "", {"flag": {"flagStatus": "flagged"}}),
    "unflag": ("PATCH", "", {"flag": {"flagStatus": "notFlagged"}}),
    "mark_read": ("PATCH", "", {"isRead": True}),
    "mark_unread": ("PATCH", "", {"isRead": False}),
}


@dataclass(frozen=True)
class BulkMailResult:
    """Per-message outcome of a Microsoft Graph `$batch` mail modification."""

    succeeded: tuple[str, ...] = ()
    failed: tuple[tuple[str, str], ...] = ()


async def bulk_modify_messages(
    http: httpx.AsyncClient,
    access_token: str,
    message_ids: Sequence[str],
    operation: BulkMailOp,
    *,
    destination_folder_id: str | None = None,
) -> BulkMailResult:
    """Apply `operation` to every message in `message_ids` via Graph `POST /v1.0/$batch`,
    chunked to at most 20 sub-requests per call. Raises ValueError when `operation == "move"`
    lacks `destination_folder_id`, or ProviderError when the batch request itself fails."""
    if operation == "move" and not (destination_folder_id or "").strip():
        raise ValueError("destination_folder_id is required when operation is 'move'.")
    ids = list(message_ids)
    if not ids:
        return BulkMailResult()
    succeeded: list[str] = []
    failed: list[tuple[str, str]] = []
    for start in range(0, len(ids), GRAPH_BATCH_LIMIT):
        chunk = ids[start : start + GRAPH_BATCH_LIMIT]
        chunk_ok, chunk_err = await _send_batch(
            http, access_token, chunk, operation, destination_folder_id
        )
        succeeded.extend(chunk_ok)
        failed.extend(chunk_err)
    return BulkMailResult(succeeded=tuple(succeeded), failed=tuple(failed))


async def export_eml(http: httpx.AsyncClient, access_token: str, message_id: str) -> bytes:
    """Raw RFC 822 `.eml` bytes of one Outlook message via `/$value`. Raises ProviderError."""
    response = await http.get(
        f"{GRAPH}/me/messages/{segment(message_id)}/$value",
        headers={"Authorization": f"Bearer {access_token}", "Prefer": 'IdType="ImmutableId"'},
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.content


def fallback_filter(fields: SearchFields, zone: tzinfo) -> str | None:
    """OData `$filter` for text/subject searches when Graph `$search` finds zero messages on older
    or unindexed mailboxes; None when no text or subject term was requested."""
    if not (fields.subject or fields.words):
        return None
    clauses: list[str] = []
    if fields.after:
        clauses.append(f"receivedDateTime ge {_instant(fields.after, zone)}")
    if fields.before:
        clauses.append(f"receivedDateTime lt {_instant(fields.before, zone)}")
    if fields.unread:
        clauses.append("isRead eq false")
    if fields.has_attachment:
        clauses.append("hasAttachments eq true")
    if fields.sender and (sender := _clean_term(fields.sender)):
        quoted = _odata_string(sender)
        clauses.append(
            f"(contains(from/emailAddress/address, {quoted}) or "
            f"contains(from/emailAddress/name, {quoted}))"
        )
    if fields.subject and (subject := _clean_term(fields.subject)):
        clauses.append(f"contains(subject, {_odata_string(subject)})")
    if fields.words and (words := _clean_term(fields.words)):
        quoted = _odata_string(words)
        clauses.append(f"(contains(subject, {quoted}) or contains(bodyPreview, {quoted}))")
    return " and ".join(clauses) if clauses else None


async def _send_batch(
    http: httpx.AsyncClient,
    access_token: str,
    chunk: list[str],
    operation: BulkMailOp,
    destination_folder_id: str | None,
) -> tuple[list[str], list[tuple[str, str]]]:
    entries = [(str(index), message_id) for index, message_id in enumerate(chunk, start=1)]
    requests = [
        _subrequest(req_id, message_id, operation, destination_folder_id)
        for req_id, message_id in entries
    ]
    response = await http.post(
        f"{GRAPH}/$batch",
        json={"requests": requests},
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "Prefer": 'IdType="ImmutableId"',
        },
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    payload: Json = response.json() if response.content else {}
    return _collect_batch_outcomes(entries, payload)


def _subrequest(
    req_id: str,
    message_id: str,
    operation: BulkMailOp,
    destination_folder_id: str | None,
) -> Json:
    if operation == "move":
        method, suffix, body = "POST", "/move", {"destinationId": destination_folder_id}
    else:
        method, suffix, body = _STATIC_OPS[operation]
    item: Json = {
        "id": req_id,
        "method": method,
        "url": f"/me/messages/{segment(message_id)}{suffix}",
    }
    if body is not None:
        item["headers"] = {"Content-Type": "application/json"}
        item["body"] = body
    return item


def _collect_batch_outcomes(
    entries: list[tuple[str, str]], payload: Json
) -> tuple[list[str], list[tuple[str, str]]]:
    raw_responses = payload.get("responses")
    by_id: dict[str, Json] = {}
    if isinstance(raw_responses, list):
        for item in cast(list[object], raw_responses):
            if isinstance(item, dict):
                entry = cast(Json, item)
                by_id[str(entry.get("id", ""))] = entry
    succeeded: list[str] = []
    failed: list[tuple[str, str]] = []
    for req_id, message_id in entries:
        reply = by_id.get(req_id)
        if reply is None:
            failed.append((message_id, "Missing response from Microsoft Graph batch."))
            continue
        status = int(reply.get("status", 0))
        if 200 <= status < 300:
            succeeded.append(message_id)
        else:
            failed.append((message_id, _subresponse_error(status, reply.get("body"))))
    return succeeded, failed


def _subresponse_error(status: int, body: object) -> str:
    if isinstance(body, dict):
        error = cast(Json, body).get("error")
        if isinstance(error, dict):
            details = cast(Json, error)
            code = str(details.get("code") or "").strip()
            message = str(details.get("message") or "").strip()
            if code and message:
                return f"{code}: {message}"
            if code or message:
                return code or message
    return f"HTTP {status}"


def _clean_term(value: str) -> str:
    cleaned = " ".join(value.strip().split())
    if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _odata_string(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _instant(day: date, zone: tzinfo) -> str:
    return datetime.combine(day, time(), tzinfo=zone).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
