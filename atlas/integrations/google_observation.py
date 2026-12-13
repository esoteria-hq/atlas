"""Google watch and incremental source requests retain provider-owned resource identities."""

from datetime import UTC, datetime
from typing import Any

import httpx

from atlas.integrations.errors import provider_error
from atlas.integrations.url_parts import segment

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3"
DRIVE = "https://www.googleapis.com/drive/v3"
# The change feed includes the user's shared drives, not only My Drive.
ALL_DRIVES = {"supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}


async def request(
    http: httpx.AsyncClient,
    token: str,
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response = await http.request(
        method, url, params=params, json=body, headers={"Authorization": "Bearer " + token}
    )
    if response.is_error:
        raise provider_error("Google", response)
    return response.json() if response.content else {} if response.content else {}


# Mail Gmail never tells Atlas of: spam and the bin; promotions are told, and the Decision model
# judges them (docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md).
QUIET_LABELS = ("SPAM", "TRASH")


async def watch_gmail(http: httpx.AsyncClient, token: str, topic: str) -> dict[str, Any]:
    return await request(
        http,
        token,
        "POST",
        GMAIL + "/watch",
        body={
            "topicName": topic,
            "labelIds": list(QUIET_LABELS),
            "labelFilterBehavior": "exclude",
        },
    )


async def stop_gmail(http: httpx.AsyncClient, token: str) -> None:
    """Gmail stops posting this mailbox's changes."""
    await request(http, token, "POST", GMAIL + "/stop")


async def watch_channel(
    http: httpx.AsyncClient,
    token: str,
    product: str,
    resource: str,
    channel: dict[str, Any],
    marker: str | None,
) -> dict[str, Any]:
    if product == "calendar":
        url, params = CALENDAR + "/calendars/" + segment(resource) + "/events/watch", None
    elif product == "drive" and marker:
        url, params = DRIVE + "/changes/watch", {"pageToken": marker, **ALL_DRIVES}
    else:
        raise ValueError("A Drive watch requires the saved change page token.")
    return await request(http, token, "POST", url, body=channel, params=params)


async def drive_start(http: httpx.AsyncClient, token: str) -> str:
    result = await request(
        http, token, "GET", DRIVE + "/changes/startPageToken", params={"supportsAllDrives": "true"}
    )
    return str(result["startPageToken"])


async def calendar_page(
    http: httpx.AsyncClient,
    token: str,
    calendar: str,
    marker: str | None,
    cursor: str | None,
    window: tuple[float, float] | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "maxResults": 100,
        "showDeleted": "true",
        "singleEvents": "true",
        "fields": "nextPageToken,nextSyncToken,items(id)",
    }
    if marker:
        params["syncToken"] = marker
    elif window:
        params["timeMin"] = datetime.fromtimestamp(window[0], UTC).isoformat()
        params["timeMax"] = datetime.fromtimestamp(window[1], UTC).isoformat()
    if cursor:
        params["pageToken"] = cursor
    response = await http.get(
        CALENDAR + "/calendars/" + segment(calendar) + "/events",
        params=params,
        headers={"Authorization": "Bearer " + token},
    )
    if response.status_code == 410:
        return {"expired": True}
    if response.is_error:
        raise provider_error("Google", response)
    return response.json() if response.content else {}


async def drive_modified_since(
    http: httpx.AsyncClient, token: str, since: float
) -> tuple[list[str], bool]:
    """The ids of the files modified since `since` (one page of up to 100), and whether there
    were more. Raises ProviderError."""
    when = datetime.fromtimestamp(since, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    response = await http.get(
        DRIVE + "/files",
        headers={"Authorization": "Bearer " + token},
        params={
            "q": f"modifiedTime > '{when}'",
            "pageSize": 100,
            "orderBy": "modifiedTime desc",
            **ALL_DRIVES,
            "fields": "nextPageToken,files(id)",
        },
    )
    if response.is_error:
        raise provider_error("Google", response)
    found: dict[str, Any] = response.json() if response.content else {}
    return [str(file["id"]) for file in found.get("files", [])], bool(found.get("nextPageToken"))


async def drive_page(
    http: httpx.AsyncClient,
    token: str,
    marker: str,
) -> dict[str, Any]:
    response = await http.get(
        DRIVE + "/changes",
        headers={"Authorization": "Bearer " + token},
        params={
            "pageToken": marker,
            "pageSize": 100,
            "includeRemoved": "true",
            **ALL_DRIVES,
            "fields": (
                "nextPageToken,newStartPageToken,changes(changeType,fileId,removed,time,"
                "file(id,name,mimeType,modifiedTime,version,trashed))"
            ),
        },
    )

    if response.status_code == 410:
        return {"expired": True}
    if response.is_error:
        raise provider_error("Google", response)
    return response.json() if response.content else {}
