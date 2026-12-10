"""Google observations reload bounded current resources without treating absence as completion."""

import hashlib
import json
from dataclasses import asdict
from typing import Any

from atlas.connections import files
from atlas.connections.reach import Reach
from atlas.integrations import google_observation as google
from atlas.integrations.errors import ProviderError
from atlas.integrations.url_parts import segment

_CALENDAR_EVENT_FIELDS = (
    "id,status,htmlLink,iCalUID,summary,description,location,eventType,"
    "start,end,originalStartTime,recurrence,recurringEventId,hangoutLink,"
    "organizer(email,displayName,self),"
    "attendees(email,displayName,responseStatus,optional,comment,resource,self),"
    "conferenceData(entryPoints(uri,entryPointType,label)),"
    "attachments(fileUrl,title,mimeType,fileId)"
)


def fingerprint(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


async def snapshot(
    reach: Reach, product: str, resource: str, item: str, *, fields: str | None = None
) -> dict[str, Any]:
    reference = {"connection_id": reach.connection.id, "resource": resource, "item": item}
    try:
        if product == "drive":
            metadata, text = await files.read_text(reach, item)
            current = {
                "file": asdict(metadata),
                "text": text[:24000],
                "complete_text": len(text) <= 24000 and not text.startswith("[Incomplete"),
            }
        elif product == "calendar":
            current = await reach.call(
                lambda token: google.request(
                    reach.http,
                    token,
                    "GET",
                    google.CALENDAR
                    + "/calendars/"
                    + segment(resource)
                    + "/events/"
                    + segment(item),
                    params={"fields": fields or _CALENDAR_EVENT_FIELDS},
                )
            )
        else:
            raise ValueError("Unsupported Google resource.")
    except files.Unreadable as error:
        metadata = await files.item(reach, item)
        current = {
            "file": asdict(metadata),
            "text": None,
            "complete_text": False,
            "reading_problem": str(error),
        }
    except ProviderError as error:
        if error.kind != "not_found":
            raise
        return {
            "source_reference": reference,
            "current_resource": None,
            "source_absent": True,
            "complete_history": False,
            "meaning": (
                "The resource is absent. Absence is not evidence that its "
                "unfinished outcome was fulfilled."
            ),
        }
    return {"source_reference": reference, "current_resource": current, "complete_history": False}
