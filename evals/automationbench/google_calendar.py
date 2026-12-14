"""Google Calendar between Atlas and AutomationBench: AutomationBench wraps its answers
(`{"success", "events"}`, `{"event"}`), sends missing fields as nulls and marks no calendar
primary, so its answers are unwrapped into Google's resources; it has no free/busy, so that is
read from the calendar's events."""

import re
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import quote, unquote

import httpx

from evals.automationbench.calls import (
    Fetch,
    Json,
    answer,
    asked_as_sent,
    json_object,
    json_objects,
    one_call,
    parsed,
)
from evals.automationbench.world import Asked


class GoogleCalendar:
    def __init__(self, user_address: str) -> None:
        self._user = user_address

    def owns(self, request: httpx.Request) -> bool:
        host, path = request.url.host, request.url.path
        return host == "calendar.googleapis.com" or (
            host == "www.googleapis.com" and path.startswith("/calendar/")
        )

    def answer_here(self, request: httpx.Request) -> httpx.Response | None:
        if request.url.path.endswith("/channels/stop") or request.url.path.endswith("/watch"):
            return answer(request, 200, {"id": "bench", "resourceId": "bench"})
        return None

    def asked(self, request: httpx.Request) -> Asked:
        sent = asked_as_sent(request)
        if not request.url.path.endswith("/freeBusy"):
            url = self._rewrite_primary_url(sent.url)
            return Asked(sent.method, url, sent.params, sent.body)
        body = json_object(sent.body) or {}
        first = self._resolve_calendar_id(_free_busy_ids(body)[0])
        return _free_busy_asked(sent, first, body)

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        if request.url.path.endswith("/freeBusy"):
            return await self._answer_free_busy(request, fetch)
        return await one_call(self, request, fetch)

    async def _answer_free_busy(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        sent = asked_as_sent(request)
        body = json_object(sent.body) or {}
        calendars: Json = {}
        for calendar_id in _free_busy_ids(body):
            resolved = self._resolve_calendar_id(calendar_id)
            text = await fetch(_free_busy_asked(sent, resolved, body))
            calendars[calendar_id] = _free_busy_entry(json_object(parsed(text)))
        return answer(request, 200, {"kind": "calendar#freeBusy", "calendars": calendars})

    def _resolve_calendar_id(self, calendar_id: str) -> str:
        return "primary" if unquote(calendar_id).lower() == self._user.lower() else calendar_id

    def _rewrite_primary_url(self, url: str) -> str:
        if not self._user:
            return url
        raw = re.escape(self._user)
        encoded = re.escape(quote(self._user, safe=""))
        pattern = re.compile(rf"(/calendars/)(?:{encoded}|{raw})(?=/|$)", re.IGNORECASE)
        return pattern.sub(r"\1primary", url)

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        found = json_object(parsed(text))
        if found is None:
            return answer(request, 200, parsed(text))
        if (error := found.get("error")) is not None:
            words = str((json_object(error) or {}).get("message") or error)
            if "not found" in words.lower():
                status = 404
            elif "account is connected to this workspace" in words:
                status = 403
            else:
                status = 400
            return answer(request, status, {"error": {"code": status, "message": words}})
        path = request.url.path
        if path.endswith("/freeBusy"):
            return answer(request, 200, self._free_busy(request, found))
        if "calendars" in found:
            calendars = [_without_nulls(c) for c in json_objects(found["calendars"])]
            if not calendars:
                calendars = [
                    {
                        "id": "primary",
                        "summary": self._user,
                        "primary": True,
                        "accessRole": "owner",
                        "timeZone": "UTC",
                    }
                ]
            elif not any(c.get("primary") for c in calendars):
                calendars[0]["primary"] = True
            return answer(request, 200, {"items": calendars})
        if "events" in found:
            events = [self._event(e) for e in json_objects(found["events"])]
            return answer(request, 200, {"items": events})
        if (event := json_object(found.get("event"))) is not None:
            return answer(request, 200, self._event(event))
        if request.method == "DELETE":
            return answer(request, 204)
        return answer(request, 200, _without_nulls(found))

    def _event(self, event: Json) -> Json:
        shaped = _without_nulls(event)
        for edge in ("start", "end"):
            when = json_object(shaped.get(edge))
            if when is not None and isinstance(when.get("dateTime"), str):
                dt = datetime.fromisoformat(when["dateTime"].replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    when["dateTime"] = dt.replace(tzinfo=UTC).isoformat()
        shaped.setdefault("organizer", {"email": self._user, "self": True})
        shaped.setdefault("status", "confirmed")
        return shaped

    def _free_busy(self, request: httpx.Request, found: Json) -> Json:
        body = json_object(parsed(request.content.decode() or "{}")) or {}
        ids = _free_busy_ids(body)
        return {"kind": "calendar#freeBusy", "calendars": {ids[0]: _free_busy_entry(found)}}


def _free_busy_ids(body: Json) -> list[str]:
    return [str(i["id"]) for i in json_objects(body.get("items")) if i.get("id")] or ["primary"]


def _free_busy_asked(sent: Asked, calendar_id: str, body: Json) -> Asked:
    base = sent.url.removesuffix("/freeBusy")
    params = {k: body[k] for k in ("timeMin", "timeMax") if k in body} | {"singleEvents": "true"}
    return Asked("GET", f"{base}/calendars/{calendar_id}/events", params)


def _free_busy_entry(found: Json | None) -> Json:
    if found is None:
        return {"errors": [{"domain": "global", "reason": "backendError"}]}
    if (error := found.get("error")) is not None:
        words = str((json_object(error) or {}).get("message") or error)
        reason = "notFound" if "not found" in words.lower() else "backendError"
        return {"errors": [{"domain": "global", "reason": reason}]}
    busy = [
        {"start": _moment(e, "start"), "end": _moment(e, "end")}
        for e in json_objects(found.get("events"))
        if e.get("transparency") != "transparent"
    ]
    return {"busy": busy}


def _moment(event: Json, edge: str) -> str:
    when = json_object(event.get(edge)) or {}
    moment = when.get("dateTime") or f"{when.get('date')}T00:00:00Z"
    return datetime.fromisoformat(str(moment)).isoformat()


def _without_nulls(value: Any) -> Any:
    if isinstance(value, dict):
        held = json_object(value) or {}
        return {k: _without_nulls(v) for k, v in held.items() if v is not None}
    if isinstance(value, list):
        return [_without_nulls(v) for v in cast(list[Any], value) if v is not None]
    return value
