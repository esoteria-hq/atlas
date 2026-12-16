"""Outlook mail over Microsoft Graph: search (KQL) grouped into conversations, a conversation as
plain text (the user's unsent drafts in it marked as drafts), attachments, and sending or saving an
email as a draft first (so what is sent has an id, kept in Sent Items by asking for immutable ids),
a reply made with createReply so it stays in its conversation. A draft is made, given each
attachment (a large one in pieces, through an upload session) and sent in separate steps, so a step
Graph refuses can be tried again alone."""

import asyncio
import base64
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.integrations import graph_stamps
from atlas.integrations.email_format import to_html
from atlas.integrations.errors import ProviderError, provider_error
from atlas.integrations.mail_text import html_to_text, shown_inside
from atlas.integrations.mail_types import (
    Attachment,
    InsidePicture,
    MailMessage,
    MailThread,
    Outgoing,
    ReplyTo,
    SearchFields,
    ThreadSummary,
    answering,
    reply_all_cc,
)
from atlas.integrations.mail_unwrap import unwrap_hard_wrapped
from atlas.integrations.microsoft import GRAPH
from atlas.integrations.outlook_bulk import (
    GRAPH_BATCH_LIMIT as GRAPH_BATCH_LIMIT,
)
from atlas.integrations.outlook_bulk import (
    BulkMailOp as BulkMailOp,
)
from atlas.integrations.outlook_bulk import (
    BulkMailResult as BulkMailResult,
)
from atlas.integrations.outlook_bulk import (
    bulk_modify_messages as bulk_modify_messages,
)
from atlas.integrations.outlook_bulk import (
    export_eml as export_eml,
)
from atlas.integrations.outlook_bulk import (
    fallback_filter,
)
from atlas.integrations.outlook_reading import received_seconds
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

_LIST = "id,conversationId,subject,from,receivedDateTime,isRead,bodyPreview,isDraft"
_READ = (
    "id,internetMessageId,conversationId,subject,from,toRecipients,ccRecipients,"
    "receivedDateTime,body,hasAttachments,isDraft,internetMessageHeaders"
)
_REPLY = "id,subject,from,toRecipients,ccRecipients,replyTo,receivedDateTime,isDraft"
# Graph takes attachments of up to 3 MB in one request; larger ones go up through an upload
# session, in pieces of under 4 MB each.
_SIMPLE_ATTACHMENT = 3 * 1024 * 1024
_PIECE = 3 * 1024 * 1024
# Where Graph may send an attachment's pieces: Microsoft's own hosts, over https.
_UPLOAD_DOMAINS = (".office.com", ".office365.com", ".microsoft.com")
# Before any mail, for a filter that must name the received time first.
_EVER = "1900-01-01T00:00:00Z"
_DAY = timedelta(days=1)


def search_query(fields: SearchFields) -> str:
    """The fields as Outlook's search words (KQL); empty when only days or unread are asked,
    which a filter says exactly. KQL can't say unread, and Graph takes no `$filter` beside
    `$search`, so with words unread is filtered after. KQL takes a received date as a whole day
    in a zone Graph doesn't name, so the days are widened by one either side and kept to the
    user's days after."""
    said = [
        *([f"from:{_phrase(fields.sender)}"] if fields.sender else []),
        *([f"to:{_phrase(fields.to)}"] if fields.to else []),
        *([f"subject:{_phrase(fields.subject)}"] if fields.subject else []),
        *([fields.words] if fields.words else []),
    ]
    also = [
        *(["hasattachments:true"] if fields.has_attachment else []),
        *([fields.native] if fields.native else []),
    ]
    if not (said or also):
        return ""
    days = [
        *([f"received>={(fields.after - _DAY).isoformat()}"] if fields.after else []),
        *([f"received<{(fields.before + _DAY).isoformat()}"] if fields.before else []),
    ]
    return " ".join([*said, *days, *also])


def _received(fields: SearchFields, zone: tzinfo) -> list[str]:
    """The filter for a search with no words: its days to the instant, then unread. Graph sorts
    a filtered list only when the sorted property leads the filter."""
    after, before, unread = fields.after, fields.before, fields.unread
    if not (after or before or unread):
        return []
    return [
        f"receivedDateTime ge {_instant(after, zone) if after else _EVER}",
        *([f"receivedDateTime lt {_instant(before, zone)}"] if before else []),
        *(["isRead eq false"] if unread else []),
    ]


def _on_the_days(message: Json, fields: SearchFields, zone: tzinfo) -> bool:
    received = datetime.fromisoformat(str(message.get("receivedDateTime", _EVER)))
    return (not fields.after or received >= _midnight(fields.after, zone)) and (
        not fields.before or received < _midnight(fields.before, zone)
    )


def _instant(day: date, zone: tzinfo) -> str:
    return _midnight(day, zone).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _midnight(day: date, zone: tzinfo) -> datetime:
    return datetime.combine(day, time(), tzinfo=zone)


def _phrase(value: str) -> str:
    """A KQL phrase, which can't hold a double quote."""
    return '"' + " ".join(value.replace('"', " ").split()) + '"'


async def search(
    http: httpx.AsyncClient, access_token: str, fields: SearchFields, *, zone: tzinfo, limit: int
) -> list[ThreadSummary]:
    """The conversations the fields find, newest first; a day starts at midnight in `zone`.
    Raises ProviderError."""
    query = search_query(fields)
    params: Json = {"$select": _LIST, "$top": min(limit * 5, 250)}
    if query:
        # Graph reads the whole clause in double quotes, its own quotes and backslashes escaped.
        escaped = query.replace("\\", "\\\\").replace('"', '\\"')
        params["$search"] = f'"{escaped}"'
    else:
        params["$orderby"] = "receivedDateTime desc"
        clauses = _received(fields, zone)
        if clauses:
            params["$filter"] = " and ".join(clauses)
    found = await _get(http, access_token, "/me/messages", params)
    messages: list[Json] = found.get("value", [])
    if query and not messages and (odata_filter := fallback_filter(fields, zone)):
        fallback_params: Json = {
            "$select": _LIST,
            "$top": min(limit * 5, 250),
            "$filter": odata_filter,
        }
        fallback_found = await _get(http, access_token, "/me/messages", fallback_params)
        messages = fallback_found.get("value", [])
    if fields.unread:
        messages = [message for message in messages if not message.get("isRead", True)]
    if query and (fields.after or fields.before):
        messages = [message for message in messages if _on_the_days(message, fields, zone)]
    threads: dict[str, list[Json]] = {}
    for message in sorted(messages, key=lambda m: str(m.get("receivedDateTime", "")), reverse=True):
        threads.setdefault(str(message.get("conversationId", message["id"])), []).append(message)
    return [_summary(conversation, mail) for conversation, mail in list(threads.items())[:limit]]


async def read_thread(
    http: httpx.AsyncClient, access_token: str, conversation_id: str
) -> MailThread:
    """Every message of a conversation, oldest first: its HTML as its sender made it, and its
    words with each link's address. Raises ProviderError."""
    params = {"$filter": f"conversationId eq '{conversation_id}'", "$select": _READ, "$top": 100}
    found = await _get(http, access_token, "/me/messages", params)
    messages: list[Json] = sorted(found.get("value", []), key=lambda m: str(m["receivedDateTime"]))
    if not messages:
        raise ProviderError("not_found", "Microsoft has no such conversation.")
    # Each message's files are listed in a request of its own: all at once, not one by one.
    read = list(await asyncio.gather(*(_message(http, access_token, m) for m in messages)))
    return MailThread(conversation_id, read[0].subject, read)


async def read_message(http: httpx.AsyncClient, access_token: str, message_id: str) -> MailMessage:
    """One message in full: its HTML, words and attachments. Raises ProviderError."""
    found = await _get(
        http, access_token, f"/me/messages/{segment(message_id)}", {"$select": _READ}
    )
    return await _message(http, access_token, found)


async def reply_to(
    http: httpx.AsyncClient, access_token: str, conversation_id: str, *, account: str
) -> ReplyTo:
    """How `account` answers the conversation's newest message sent (never the user's unsent
    draft): to whom as `answering` says; `in_reply_to` is that message's Graph id, which
    createReply answers."""
    params = {"$filter": f"conversationId eq '{conversation_id}'", "$select": _REPLY, "$top": 100}
    found = await _get(http, access_token, "/me/messages", params)
    messages: list[Json] = sorted(
        found.get("value", []), key=lambda m: str(m.get("receivedDateTime", ""))
    )
    if not messages:
        raise ProviderError("not_found", "Microsoft has no such conversation.")
    written = [m for m in messages if not m.get("isDraft")] or messages
    last = written[-1]
    written_all = [
        (
            _person(each.get("from")),
            ", ".join(_person(r) for r in each.get("replyTo", [])),
            ", ".join(_person(r) for r in each.get("toRecipients", [])),
            ", ".join(_person(r) for r in each.get("ccRecipients", [])),
        )
        for each in written
    ]
    to = answering([(s, r, t) for s, r, t, _ in written_all], account)
    cc = reply_all_cc(written_all, account, to=to)
    subject = str(messages[0].get("subject", ""))
    return ReplyTo(
        to=to,
        subject=subject if subject.lower().startswith(("re:", "re ")) else f"Re: {subject}",
        in_reply_to=str(last["id"]),
        references="",
        cc=cc,
    )


async def attachment(
    http: httpx.AsyncClient, access_token: str, message_id: str, attachment_id: str
) -> bytes:
    found = await _get(
        http,
        access_token,
        f"/me/messages/{segment(message_id)}/attachments/{segment(attachment_id)}",
        {},
    )
    return base64.b64decode(str(found.get("contentBytes", "")))


async def attachment_info(
    http: httpx.AsyncClient, access_token: str, message_id: str, attachment_id: str
) -> Attachment:
    found = await _get(
        http,
        access_token,
        f"/me/messages/{segment(message_id)}/attachments/{segment(attachment_id)}",
        {},
    )
    return Attachment(
        name=str(found.get("name", "")),
        size=int(found.get("size", 0)),
        attachment_id=attachment_id,
        mime_type=str(found.get("contentType") or "application/octet-stream"),
    )


async def folder_id(http: httpx.AsyncClient, access_token: str, name: str) -> str:
    """The id of a mail folder by its well-known name ("deleteditems"). Raises ProviderError."""
    found = await _get(http, access_token, f"/me/mailFolders/{segment(name)}", {"$select": "id"})
    return str(found.get("id", ""))


async def web_link(http: httpx.AsyncClient, access_token: str, message_id: str) -> str | None:
    """Where the message opens in Outlook on the web, as Graph gives it; None when it gives none.
    Raises ProviderError."""
    found = await _call(
        http, access_token, "GET", f"/me/messages/{segment(message_id)}?$select=webLink"
    )
    link = found.get("webLink")
    return link if isinstance(link, str) and link.startswith("https://") else None


async def draft_version(http: httpx.AsyncClient, access_token: str, draft_id: str) -> str | None:
    """The draft's changeKey, which changes whenever it does; None once it is no draft (sent).
    Raises ProviderError (not_found once it is gone)."""
    path = f"/me/messages/{segment(draft_id)}?$select=changeKey,isDraft"
    found = await _call(http, access_token, "GET", path)
    return str(found["changeKey"]) if found.get("isDraft") else None


async def delete_message(http: httpx.AsyncClient, access_token: str, message_id: str) -> None:
    """Move a message (a draft Atlas saved) to Deleted Items. Raises ProviderError (not_found
    once it is gone)."""
    await _call(http, access_token, "DELETE", f"/me/messages/{segment(message_id)}")


async def send_draft(http: httpx.AsyncClient, access_token: str, draft_id: str) -> str:
    """Send a draft `create_draft` made; its id, which stays the same in Sent Items (immutable
    ids). Raises ProviderError."""
    await _call(http, access_token, "POST", f"/me/messages/{segment(draft_id)}/send")
    return draft_id


async def find_sent(http: httpx.AsyncClient, access_token: str, stamp: str) -> str | None:
    """The id (immutable, as `send_draft` gives it) of the email in Sent Items carrying `stamp`;
    None when none does. Raises ProviderError."""
    response = await http.get(
        GRAPH + "/me/mailFolders/sentitems/messages",
        params={"$filter": graph_stamps.carrying(stamp), "$select": "id", "$top": 1},
        headers={"Authorization": f"Bearer {access_token}", "Prefer": 'IdType="ImmutableId"'},
    )
    if response.is_error:
        raise provider_error("Microsoft", response)
    found: list[Json] = response.json().get("value", [])
    return str(found[0]["id"]) if found else None


async def create_draft(http: httpx.AsyncClient, access_token: str, email: Outgoing) -> str:
    """Save it to the account's drafts, without its attachments (`attach` adds each); the
    draft's id. Raises ProviderError."""
    content = {
        "subject": email.subject,
        # Its marks as HTML, as the card shows them (atlas/integrations/email_format.py).
        "body": {
            "contentType": "HTML",
            "content": to_html(email.body, email.signature, email.footer, email.forwarded_html),
        },
        "toRecipients": _recipients(email.to),
        "ccRecipients": _recipients(email.cc),
        "bccRecipients": _recipients(email.bcc),
    }
    if email.stamp:
        content["singleValueExtendedProperties"] = graph_stamps.stamped(email.stamp)
    if email.thread_id and email.in_reply_to:
        reply = await _call(
            http,
            access_token,
            "POST",
            f"/me/messages/{segment(email.in_reply_to)}/createReply",
        )
        draft_id = str(reply["id"])
        await _call(
            http,
            access_token,
            "PATCH",
            f"/me/messages/{segment(draft_id)}",
            content,
        )
    else:
        draft_id = str((await _call(http, access_token, "POST", "/me/messages", content))["id"])
    return draft_id


async def attach(
    http: httpx.AsyncClient, access_token: str, draft_id: str, file: tuple[str, str, bytes]
) -> None:
    """Attach `file` (name, MIME type, bytes) to the draft: in one request up to 3 MB, else in
    pieces through an upload session. Raises ProviderError."""
    name, mime_type, data = file
    path = f"/me/messages/{segment(draft_id)}/attachments"
    if len(data) <= _SIMPLE_ATTACHMENT:
        await _call(
            http,
            access_token,
            "POST",
            path,
            {
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": name,
                "contentType": mime_type,
                "contentBytes": base64.b64encode(data).decode(),
            },
        )
        return
    item = {"attachmentType": "file", "name": name, "size": len(data), "contentType": mime_type}
    session = await _call(
        http, access_token, "POST", f"{path}/createUploadSession", {"AttachmentItem": item}
    )
    upload_url = str(session.get("uploadUrl", ""))
    _check_upload_url(upload_url)
    for start in range(0, len(data), _PIECE):
        piece = data[start : start + _PIECE]
        end = start + len(piece) - 1
        # The upload URL carries its own authorization: Graph refuses a bearer token here.
        response = await http.put(
            upload_url,
            content=piece,
            headers={
                "Content-Type": "application/octet-stream",
                "Content-Range": f"bytes {start}-{end}/{len(data)}",
            },
        )
        if response.is_error:
            raise provider_error("Microsoft", response)


def _check_upload_url(url: str) -> None:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or parts.port or not host.endswith(_UPLOAD_DOMAINS):
        raise ProviderError("failed", "Microsoft gave Atlas an upload address it doesn't trust.")


async def _message(http: httpx.AsyncClient, access_token: str, message: Json) -> MailMessage:
    body: Json = message.get("body", {})
    content = str(body.get("content", ""))
    marked = str(body.get("contentType", "")).lower() == "html"
    text = html_to_text(content, link_addresses=True) if marked else unwrap_hard_wrapped(content)
    html = content if marked else ""
    shown = shown_inside(html)
    attachments: list[Attachment] = []
    inside: list[InsidePicture] = []
    # Graph's hasAttachments leaves out every file marked inline: a signature's logo, and a photo
    # Apple Mail attaches inline. So every message's are listed.
    if "id" in message:
        listed = await _get(
            http,
            access_token,
            f"/me/messages/{segment(str(message['id']))}/attachments",
            {"$select": "id,name,size,contentType,isInline,contentId"},
        )
        for item in listed.get("value", []):
            mime_type = str(item.get("contentType") or "application/octet-stream")
            content_id = str(item.get("contentId") or "").strip().strip("<>").strip()
            if content_id and content_id.lower() in shown:
                inside.append(
                    InsidePicture(
                        content_id=content_id, mime_type=mime_type, attachment_id=str(item["id"])
                    )
                )
                continue
            attachments.append(
                Attachment(
                    name=str(item.get("name", "")),
                    size=int(item.get("size", 0)),
                    attachment_id=str(item["id"]),
                    mime_type=mime_type,
                )
            )
    return MailMessage(
        message_id=str(message["id"]),
        sender=_person(message.get("from")),
        to=", ".join(_person(r) for r in message.get("toRecipients", [])),
        cc=", ".join(_person(r) for r in message.get("ccRecipients", [])),
        date=str(message.get("receivedDateTime", "")),
        subject=str(message.get("subject", "")),
        text=text.strip(),
        attachments=attachments,
        rfc_message_id=str(message.get("internetMessageId") or "").strip(),
        html=html,
        inside=inside,
        draft=bool(message.get("isDraft")),
        authentication=next(
            (
                str(header.get("value", ""))
                for header in cast(list[Json], message.get("internetMessageHeaders") or [])
                if str(header.get("name", "")).lower() == "authentication-results"
            ),
            "",
        ),
    )


def _summary(conversation_id: str, found_newest_first: list[Json]) -> ThreadSummary:
    newest_first = [m for m in found_newest_first if not m.get("isDraft")] or found_newest_first
    newest = newest_first[0]
    received = str(newest.get("receivedDateTime", ""))
    return ThreadSummary(
        thread_id=conversation_id,
        subject=str(newest_first[-1].get("subject", "")),
        sender=_person(newest.get("from")),
        date=received,
        messages=len(newest_first),
        unread=any(not message.get("isRead", True) for message in newest_first),
        snippet=str(newest.get("bodyPreview", "")),
        received=received_seconds(received),
    )


def _person(recipient: object) -> str:
    if not isinstance(recipient, dict):
        return ""
    address = cast(Json, cast(Json, recipient).get("emailAddress") or {})
    name, email = str(address.get("name", "")), str(address.get("address", ""))
    return f"{name} <{email}>" if name and name != email else email


def _recipients(addresses: list[str]) -> list[Json]:
    found: list[Json] = []
    for address in addresses:
        name, _, rest = address.partition("<")
        email = rest.rstrip(">").strip() if rest else address.strip()
        found.append(
            {"emailAddress": {"address": email, **({"name": name.strip()} if rest else {})}}
        )
    return found


async def _get(
    http: httpx.AsyncClient,
    access_token: str,
    path: str,
    params: Json,
) -> Json:
    headers = {"Authorization": f"Bearer {access_token}"}
    if "$search" in params:
        # Graph needs this header to search messages.
        headers["ConsistencyLevel"] = "eventual"
    response = await http.get(GRAPH + path, params=params, headers=headers)
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.json()


async def _call(
    http: httpx.AsyncClient,
    access_token: str,
    method: str,
    path: str,
    body: Json | None = None,
) -> Json:
    headers = {"Authorization": f"Bearer {access_token}", "Prefer": 'IdType="ImmutableId"'}
    response = await http.request(method, GRAPH + path, json=body, headers=headers)
    if response.is_error:
        raise provider_error("Microsoft", response)
    return response.json() if response.content else {}
