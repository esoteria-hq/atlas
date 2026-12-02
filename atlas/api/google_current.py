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


def fingerprint(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


async def snapshot(reach: Reach, product: str, resource: str, item: str) -> dict[str, Any]:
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
                )
            )
        elif product == "chat":
            current = await reach.call(
                lambda token: google.request(reach.http, token, "GET", google.CHAT + "/" + item)
            )
        elif product == "meet":
            if "/transcripts/" in item:
                conference = await reach.call(
                    lambda token: google.request(
                        reach.http, token, "GET", google.MEET + "/" + item.split("/transcripts/")[0]
                    )
                )
                if conference.get("space") != resource:
                    raise ProviderError(
                        "not_allowed", "The transcript belongs to another meeting space."
                    )
            current = await reach.call(
                lambda token: google.request(reach.http, token, "GET", google.MEET + "/" + item)
            )
            if "/transcripts/" in item and current.get("state") == "FILE_GENERATED":
                entries = await reach.call(
                    lambda token: google.request(
                        reach.http,
                        token,
                        "GET",
                        google.MEET + "/" + item + "/entries",
                        params={"pageSize": 100},
                    )
                )
                current["entries"] = entries.get("transcriptEntries", [])
                current["complete_transcript"] = not bool(entries.get("nextPageToken"))
            else:
                current["complete_transcript"] = False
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
