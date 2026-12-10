"""Actual selected Graph resource context; current reads never infer fulfilment from absence."""

import hashlib
import json
import sqlite3
from dataclasses import asdict
from typing import Any, cast
from urllib.parse import unquote

from atlas import config, mail_evidence
from atlas.api import graph_mail_folders
from atlas.connections import files, mail, mail_reading
from atlas.connections.reach import Reach
from atlas.integrations import graph_pages
from atlas.integrations.errors import ProviderError
from atlas.integrations.graph_event_bindings import Binding
from atlas.store import passed_over, source_echoes


def atlas_send(database: sqlite3.Connection, connection_id: str, resource: str) -> bool:
    """Whether a selected mail resource is a message a successful email.send receipt made."""
    return resource.startswith("me/messages/") and bool(
        source_echoes.mail(
            database, connection_id, [unquote(resource.removeprefix("me/messages/"))]
        )
    )


_DRIVE_FIELDS = "id,name,driveType,webUrl"
_EVENT_FIELDS = (
    "id,subject,body,bodyPreview,start,end,isAllDay,isCancelled,location,"
    "organizer,attendees,responseStatus,onlineMeeting,recurrence,"
    "seriesMasterId,type,originalStart,iCalUId,webLink,originalStartTimeZone"
)
_TRANSCRIPT_FIELDS = "id,meetingId,createdDateTime,endDateTime,meetingOrganizer"


async def get(
    reach: Reach, path: str, *, params: dict[str, Any] | None = None, prefer: str = ""
) -> dict[str, Any]:
    return await reach.call(
        lambda token: graph_pages.get(reach.http, token, "/" + path, params, prefer=prefer)
    )


def record_passed_over(reach: Reach, resource: str, context: dict[str, Any]) -> None:
    """Keep that the mail a snapshot found ignored was passed over, and why; mail deleted before
    it was read leaves nothing to say."""
    ignored = cast(dict[str, Any], context.get("ignored_mail") or {})
    if ignored.get("reason") in (None, "gone"):
        return
    passed_over.record(
        reach.using.database,
        [
            passed_over.PassedOver(
                reach.connection.id,
                reach.connection.provider,
                "mail",
                unquote(resource.removeprefix("me/messages/")),
                ignored.get("received") or reach.now(),
                cast(passed_over.Reason, ignored["reason"]),
                container=str(ignored.get("thread") or ""),
                author=str(ignored.get("sender") or ""),
                title=str(ignored.get("subject") or ""),
            )
        ],
        now=reach.now(),
    )


async def snapshot(reach: Reach, bound: Binding, resource: str) -> dict[str, Any]:
    """Read the fixed granted resource; 404 is missing evidence and never proof of completion."""
    context: dict[str, Any] = {"complete_history": False, "source_resource": resource}
    try:
        if bound.product == "mail":
            if (ignored := await graph_mail_folders.ignored(reach, resource)) is not None:
                return {**context, "ignored_mail": asdict(ignored)}
            message_id = unquote(resource.removeprefix("me/messages/"))
            header = await mail_reading.message(reach, message_id)
            if header is None:
                context["source_deleted"] = True
            else:
                context["message"] = asdict(header)
                context["known_atlas_send"] = bool(
                    source_echoes.mail(
                        reach.using.database, reach.connection.id, [header.provider_id]
                    )
                )
                context["current_thread"] = mail_evidence.whole(
                    await mail.read_thread(reach, header.thread_id),
                    account=reach.account,
                    zone=config.rep_timezone(),
                    now=reach.using.clock(),
                )
        elif bound.product == "drive":
            if resource == bound.resource:
                context["current_drive"] = await get(
                    reach, bound.resource.removesuffix("/root"), params={"$select": _DRIVE_FIELDS}
                )
                context["next"] = "Read changed items from this drive before judging Open items."
            else:
                drive_id = bound.resource.split("/")[1]
                item_id = unquote(resource.rsplit("/", 1)[1])
                file_id = drive_id + "/" + item_id
                try:
                    metadata, text = await files.read_text(reach, file_id)
                except files.Unreadable as error:
                    metadata = await files.item(reach, file_id)
                    context.update(
                        current_file=asdict(metadata),
                        extraction_error=str(error),
                        next="Unreadable content cannot establish outcome completion.",
                    )
                    return context
                context.update(
                    current_file=asdict(metadata),
                    current_text=text[:12000],
                    content_truncated=len(text) > 12000,
                )
        elif bound.product == "teams":
            context["current_message"] = await get(reach, resource)
            context["current_conversation"] = await get(reach, bound.resource, params={"$top": 20})
            context["coverage"] = "Selected visible chat/channel only; bounded current page."
        elif bound.product == "transcripts":
            context["current_transcript"] = await transcript(reach, resource)
        else:
            context["current_event"] = await get(
                reach,
                resource,
                params={"$select": _EVENT_FIELDS},
                prefer='outlook.timezone="UTC"',
            )
            context["coverage"] = "Current calendar occurrence; cancellation is not held evidence."
    except ProviderError as error:
        if error.kind != "not_found":
            raise
        context.update(
            source_deleted=True, next="This source is absent; the outcome may still be unfinished."
        )
    return context


async def transcript(reach: Reach, resource: str) -> dict[str, Any]:
    metadata = await get(reach, resource, params={"$select": _TRANSCRIPT_FIELDS})
    response = await reach.call(
        lambda token: graph_pages.fetch(
            reach.http, token, "/" + resource + "/content", {"$format": "text/vtt"}
        )
    )
    if response.is_error:
        from atlas.integrations.errors import provider_error

        raise provider_error("Microsoft", response)
    text = response.text
    return {
        "metadata": metadata,
        "text": text[:12000],
        "content_truncated": len(text) > 12000,
        "format": "text/vtt",
        "ready": bool(text.strip()),
        "complete_history": False,
    }


def fingerprint(context: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(context, sort_keys=True, default=str).encode()).hexdigest()
