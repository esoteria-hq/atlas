"""Gmail between Atlas and AutomationBench: AutomationBench keeps each email as one flat record
(`from`, `to`, `body_plain`), where Gmail's API gives headers and base64url MIME parts, so reads are
made back into Gmail's resources; mailbox bookkeeping it doesn't simulate is answered here."""

import base64
from datetime import UTC, datetime
from email.utils import format_datetime, parseaddr
from typing import Any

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


class Gmail:
    def __init__(self, user_address: str) -> None:
        self._user = user_address

    def owns(self, request: httpx.Request) -> bool:
        host, path = request.url.host, request.url.path
        return host == "gmail.googleapis.com" or (
            host == "www.googleapis.com" and path.startswith("/gmail/")
        )

    def answer_here(self, request: httpx.Request) -> httpx.Response | None:
        path = request.url.path
        if path.endswith("/profile"):
            return answer(request, 200, {"emailAddress": self._user, "historyId": "1"})
        if path.endswith("/settings/sendAs"):
            alias = {"sendAsEmail": self._user, "isPrimary": True, "isDefault": True}
            return answer(request, 200, {"sendAs": [{**alias, "signature": ""}]})
        if path.endswith("/history"):
            return answer(request, 200, {"history": [], "historyId": "1"})
        if path.endswith("/watch"):
            return answer(request, 200, {"historyId": "1", "expiration": "4102444800000"})
        if path.endswith("/stop"):
            return answer(request, 204)
        if "/attachments/" in path:
            return _error(request, 404, "AutomationBench keeps no attachment bytes.")
        return None

    def asked(self, request: httpx.Request) -> Asked:
        return asked_as_sent(request)

    async def answer(self, request: httpx.Request, fetch: Fetch) -> httpx.Response:
        return await one_call(self, request, fetch)

    def response(self, request: httpx.Request, text: str) -> httpx.Response:
        found = json_object(parsed(text))
        if found is None:
            return answer(request, 200, parsed(text))
        if (error := json_object(found.get("error"))) is not None:
            message = str(error.get("message") or "")
            code = int(error.get("code") or 400)
            if code == 401 and "account is connected to this workspace" in message:
                code = 403
            return _error(request, code, message)
        params = request.url.params
        shape = params.get("format", "full")
        only = params.get_list("metadataHeaders") or None
        if request.method == "GET" and "/threads/" in request.url.path:
            messages = [_message(m, shape, only) for m in json_objects(found.get("messages"))]
            return answer(
                request, 200, {"id": found.get("id"), "historyId": "1", "messages": messages}
            )
        if request.method == "GET" and "/messages/" in request.url.path and "from" in found:
            return answer(request, 200, _message(found, shape, only))
        return answer(request, 200, found)


def _message(flat: Json, shape: str, only: list[str] | None) -> Json:
    sent_at = int(flat.get("internal_date") or flat.get("date") or 0)
    if 0 < sent_at < 10**11:
        sent_at *= 1000
    sender = str(flat.get("from") or "")
    if name := flat.get("from_name"):
        sender = f"{name} <{sender}>"
    headers = [
        ("From", sender),
        ("To", ", ".join(flat.get("to") or [])),
        ("Cc", ", ".join(flat.get("cc") or [])),
        ("Subject", str(flat.get("subject") or "")),
        ("Date", format_datetime(datetime.fromtimestamp(sent_at / 1000, UTC))),
        ("Message-ID", f"<{flat.get('id')}@automationbench.example>"),
        ("In-Reply-To", str(flat.get("in_reply_to") or "")),
        ("Authentication-Results", _auth_results(flat, sender)),
    ]
    named = [{"name": name, "value": value} for name, value in headers if value]
    if only is not None:
        wanted = {name.lower() for name in only}
        named = [header for header in named if header["name"].lower() in wanted]
    labels = list(flat.get("label_ids") or [])
    if flat.get("is_read") is False and "UNREAD" not in labels:
        labels.append("UNREAD")
    payload: Json = {"mimeType": "multipart/alternative", "headers": named}
    if shape == "full":
        payload["parts"] = [
            {"mimeType": kind, "filename": "", "body": {"data": _encoded(str(flat[key]))}}
            for key, kind in (("body_plain", "text/plain"), ("body_html", "text/html"))
            if flat.get(key)
        ]
    message: Json = {
        "id": flat.get("id"),
        "threadId": flat.get("thread_id"),
        "labelIds": labels,
        "snippet": str(flat.get("snippet") or flat.get("body_plain") or "")[:100],
        "internalDate": str(sent_at),
        "historyId": "1",
    }
    if shape != "minimal":
        message["payload"] = payload
    return message


def _auth_results(flat: Json, sender: str) -> str:
    explicit = flat.get("authentication_results")
    if isinstance(explicit, str) and explicit.strip():
        return explicit
    address = parseaddr(sender)[1].lower()
    domain = address.rpartition("@")[2]
    if not domain:
        return ""
    return (
        f"mx.google.com; dkim=pass header.d={domain}; spf=pass smtp.mailfrom={address}; dmarc=pass"
    )


def _encoded(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _error(request: httpx.Request, status: int, message: str) -> httpx.Response:
    reason = {
        400: "INVALID_ARGUMENT",
        403: "PERMISSION_DENIED",
        404: "NOT_FOUND",
        409: "ALREADY_EXISTS",
    }.get(status, "")
    body: dict[str, Any] = {"error": {"code": status, "message": message, "status": reason}}
    return answer(request, status, body)
