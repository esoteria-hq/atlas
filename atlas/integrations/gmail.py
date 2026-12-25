"""Gmail: Gmail's search words from plain fields, finding threads, reading one as plain text (the
user's unsent drafts in it marked as drafts), sending or saving an email (the caller has the user's
approval to send), and what reading takes into the Rolodex: messages listed by time or added since a
history id, their headers only, the send-as addresses and the history id. Each function is one
request (or a few, in order) and what it costs of Gmail's per-user quota (`LIMITS`), which the
caller keeps within before it."""

import asyncio
import base64
import html
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, tzinfo
from email.utils import getaddresses
from typing import Any
from weakref import WeakKeyDictionary

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.gmail_extras import (
    GmailQuotaExceeded as GmailQuotaExceeded,
)
from atlas.integrations.gmail_extras import (
    gmail_error,
)
from atlas.integrations.gmail_extras import (
    is_gmail_quota_error as is_gmail_quota_error,
)
from atlas.integrations.gmail_extras import (
    relaxed_search_query as relaxed_search_query,
)
from atlas.integrations.gmail_extras import (
    search_spam as search_spam,
)
from atlas.integrations.gmail_extras import (
    spam_query as spam_query,
)
from atlas.integrations.gmail_extras import (
    unspam_message as unspam_message,
)
from atlas.integrations.limits import Limit
from atlas.integrations.mail_text import html_to_text, shown_inside
from atlas.integrations.mail_types import (
    Attachment,
    DraftChanged,
    DraftInMail,
    InsidePicture,
    MailAddress,
    MailHeaders,
    MailMessage,
    MailThread,
    ReplyTo,
    SearchFields,
    SendAs,
    ThreadSummary,
    answering,
    reply_all_cc,
    service_reason,
)
from atlas.integrations.mail_unwrap import unwrap_hard_wrapped
from atlas.integrations.url_parts import segment

type Json = dict[str, Any]

_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"

# Gmail's per-user limit is 250 quota units a second, a moving average; Atlas keeps each account
# within 200 (`Line.keep_within`), leaving room for the bursts the average allows.
QUOTA = "gmail"
LIMITS = (Limit(200, 1.0, frozenset({QUOTA})),)
THREAD_UNITS = 10  # threads.list, threads.get
MESSAGE_UNITS = 5  # messages.list, messages.get, messages.attachments.get
SEND_UNITS = 100  # messages.send
DRAFT_UNITS = 15  # drafts.update, the dearest of a draft's requests
LABEL_CREATE_UNITS = 5  # labels.create (labels.list costs 1)
MODIFY_UNITS = 5  # messages.modify
ATLAS_LABEL = "Atlas"
HISTORY_UNITS = 2  # history.list
SETTINGS_UNITS = 1  # getProfile, settings.sendAs.list
# The headers a metadata read asks for, all reading takes: who, when, subject, the thread's
# Message-ID, those that mark bulk and automatic mail, and Gmail's own sender checks.
READING_HEADERS = (
    "From",
    "To",
    "Cc",
    "Bcc",
    "Subject",
    "Date",
    "Message-ID",
    "List-Unsubscribe",
    "List-Id",
    "Precedence",
    "Auto-Submitted",
    "Authentication-Results",
    "X-GitHub-Reason",
    "X-GitLab-NotificationReason",
)
# Messages reading passes over: drafts and chats are nobody writing, and spam and trash are left
# out as Gmail's message list leaves them out of the first read.
_NOT_READ = frozenset({"DRAFT", "CHAT", "SPAM", "TRASH"})
# Of those, the ones the mailbox filed away rather than nobody writing, and what reading calls them.
_QUIET = {"SPAM": "spam", "TRASH": "trash"}
# Messages a thread's newest email received is never one of: the user's unsent draft (its
# Message-ID reached nobody), and spam and trash.
_NOT_RECEIVED = frozenset({"DRAFT", "SPAM", "TRASH"})
# The tabs Gmail files what services send under: updates, social networks' and forums' mail.
_SERVICES_TABS = frozenset({"CATEGORY_UPDATES", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"})
_PART_META = "partId,filename,mimeType,body(attachmentId,size)"
_ATTACHMENT_INFO_FIELDS = (
    f"id,payload({_PART_META},parts({_PART_META},parts({_PART_META},parts({_PART_META},parts))))"
)

_TURNS: WeakKeyDictionary[httpx.AsyncClient, asyncio.Lock] = WeakKeyDictionary()


@dataclass(frozen=True)
class Added:
    """One page of what Gmail's history says was added to a mailbox since a history id."""

    message_ids: list[str]
    # The next page's token; None after the last.
    page_token: str | None
    # The mailbox's history id as this page was read.
    history_id: str
    # Added messages left out because the user's mailbox put them in spam or the bin, each with
    # which ("spam", "trash"), so reading can say it passed them over; drafts and chats are none.
    quiet: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])


def search_query(fields: SearchFields, zone: tzinfo) -> str:
    """Gmail's search words for the fields given, in Gmail's own syntax; a day starts at
    midnight in `zone`, sent in Unix seconds as Gmail reads a bare date in Pacific time."""
    sender, to, subject, words = fields.sender, fields.to, fields.subject, fields.words
    after, before, unread, has_attachment = (
        fields.after,
        fields.before,
        fields.unread,
        fields.has_attachment,
    )
    native = fields.native
    terms = [
        *([f"from:{_quoted(sender)}"] if sender else []),
        *([f"to:{_quoted(to)}"] if to else []),
        *([f"subject:{_quoted(subject)}"] if subject else []),
        *([words] if words else []),
        *([f"after:{_midnight(after, zone)}"] if after else []),
        *([f"before:{_midnight(before, zone)}"] if before else []),
        *(["is:unread"] if unread else []),
        *(["has:attachment"] if has_attachment else []),
        *([native] if native else []),
    ]
    return " ".join(terms)


async def thread_ids(
    http: httpx.AsyncClient, access_token: str, query: str, *, limit: int
) -> list[str]:
    """The ids of the threads `query` finds, newest first; each thread's summary is
    `thread_summary`, one request each. Raises ProviderError."""
    listed = await _get(
        http, access_token, "/threads", {"q": query, "maxResults": limit, "fields": "threads(id)"}
    )
    return [str(thread["id"]) for thread in listed.get("threads", [])]


async def search(
    http: httpx.AsyncClient, access_token: str, fields: SearchFields, *, zone: tzinfo, limit: int
) -> list[ThreadSummary]:
    """Threads matching `fields`, newest first, with one relaxed fallback when a strict query
    returns zero matches. Raises GmailQuotaExceeded or ProviderError."""
    ids = await thread_ids(http, access_token, search_query(fields, zone), limit=limit)
    if not ids and (fallback := relaxed_search_query(fields, zone)):
        ids = await thread_ids(http, access_token, fallback, limit=limit)
    return list(await asyncio.gather(*(thread_summary(http, access_token, tid) for tid in ids)))


async def thread_summary(
    http: httpx.AsyncClient, access_token: str, thread_id: str
) -> ThreadSummary:
    """What a search shows of a thread: its subject, its newest sender, date and snippet. Raises
    ProviderError."""
    metadata = {
        "format": "metadata",
        "metadataHeaders": ["From", "Subject", "Date"],
        "fields": "id,messages(labelIds,snippet,internalDate,payload(headers))",
    }
    return _summary(await _get(http, access_token, f"/threads/{segment(thread_id)}", metadata))


async def read_thread(http: httpx.AsyncClient, access_token: str, thread_id: str) -> MailThread:
    """Every message of a thread, oldest first, as plain text. Raises ProviderError."""
    thread = await _get(http, access_token, f"/threads/{segment(thread_id)}", {"format": "full"})
    # Turning a long thread's HTML into words holds the event loop, so threads that arrive together
    # take turns, with everything else the loop has waiting served between them.
    async with _TURNS.setdefault(http, asyncio.Lock()):
        await asyncio.sleep(0)  # noqa: TID251 - lets the loop turn once; no time passes
        messages = [_message(message) for message in thread.get("messages", [])]
    return MailThread(thread_id, messages[0].subject if messages else "", messages)


async def read_message(http: httpx.AsyncClient, access_token: str, message_id: str) -> MailMessage:
    """One message in full: its text, HTML and attachments. Raises ProviderError."""
    found = await _get(http, access_token, f"/messages/{segment(message_id)}", {"format": "full"})
    return _message(found)


async def reply_to(
    http: httpx.AsyncClient, access_token: str, thread_id: str, *, account: str
) -> ReplyTo:
    """How `account` answers the thread's newest message received (not a draft, spam or trash):
    to whom as `answering` says, by each message's Reply-To. Raises ProviderError."""
    headers = ["From", "To", "Cc", "Reply-To", "Subject", "Message-ID", "References"]
    thread = await _get(
        http,
        access_token,
        f"/threads/{segment(thread_id)}",
        {
            "format": "metadata",
            "metadataHeaders": headers,
            "fields": "messages(labelIds,payload(headers))",
        },
    )
    messages = _received(thread)
    first, last = _headers(messages[0]), _headers(messages[-1])
    written_all = [
        (each.get("from", ""), each.get("reply-to", ""), each.get("to", ""), each.get("cc", ""))
        for each in map(_headers, messages)
    ]
    to = answering([(s, r, t) for s, r, t, _ in written_all], account)
    cc = reply_all_cc(written_all, account, to=to)
    subject = first.get("subject", "")
    message_id = last.get("message-id", "")
    return ReplyTo(
        to=to,
        subject=subject if subject.lower().startswith("re:") else f"Re: {subject}",
        in_reply_to=message_id,
        references=f"{last.get('references', '')} {message_id}".strip(),
        cc=cc,
    )


async def attachment(
    http: httpx.AsyncClient, access_token: str, message_id: str, attachment_id: str
) -> bytes:
    """An attachment's bytes. Raises ProviderError."""
    found = await _get(
        http,
        access_token,
        f"/messages/{segment(message_id)}/attachments/{segment(attachment_id)}",
        {},
    )
    return _decoded_bytes(str(found.get("data", "")))


async def attachment_info(
    http: httpx.AsyncClient, access_token: str, message_id: str, attachment_id: str
) -> Attachment:
    """What the message says of one of its attachments: its name and type. Raises ProviderError
    (not_found when the message has no such attachment)."""
    message = await _get(
        http,
        access_token,
        f"/messages/{segment(message_id)}",
        {"format": "full", "fields": _ATTACHMENT_INFO_FIELDS},
    )
    for part in _parts(message.get("payload", {})):
        body = part.get("body", {})
        if part.get("filename") and body.get("attachmentId") == attachment_id:
            return Attachment(
                name=str(part["filename"]),
                size=int(body.get("size", 0)),
                attachment_id=attachment_id,
                mime_type=str(part.get("mimeType", "application/octet-stream")),
            )
    raise ProviderError("not_found", "That email has no such attachment.")


async def send(
    http: httpx.AsyncClient, access_token: str, message: bytes, *, thread_id: str | None
) -> str:
    """Send the email, in `thread_id` when it is a reply; the sent message's id. Raises
    ProviderError."""
    body: Json = {"raw": _encoded(message)}
    if thread_id:
        body["threadId"] = thread_id
    return str(
        (await _post(http, access_token, "/messages/send", body, params={"fields": "id"}))["id"]
    )


# How many emails sent around a stamped send's try Atlas reads the stamp header of, one request
# each, before it gives up telling whether the send is among them.
_SENT_LOOKED_THROUGH = 50


async def find_sent(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    message_id: str,
    stamp: str,
    stamp_header: str,
    since: float,
    until: float,
) -> str | None:
    """The id of the email a card sent, found by its Message-ID or, as Gmail may give a sent
    email a Message-ID of its own, by `stamp` in `stamp_header` among what was sent from `since` to
    before `until` (Unix seconds); None when it isn't there. Raises ProviderError, also when more
    was sent then than Atlas looks through, so it can't say."""
    query = {"q": f"rfc822msgid:{message_id.strip('<>')}", "includeSpamTrash": "true"}
    found = await _get(
        http, access_token, "/messages", {**query, "maxResults": 1, "fields": "messages(id)"}
    )
    if found.get("messages"):
        return str(found["messages"][0]["id"])
    recent = await _get(
        http,
        access_token,
        "/messages",
        {
            "q": f"in:sent after:{int(since)} before:{int(until) + 1}",
            "includeSpamTrash": "true",
            "maxResults": _SENT_LOOKED_THROUGH,
            "fields": "nextPageToken,messages(id)",
        },
    )
    if recent.get("nextPageToken"):
        raise ProviderError("failed", "More was sent then than Atlas can look through.")
    for listed in recent.get("messages", []):
        message = await _get(
            http,
            access_token,
            f"/messages/{segment(str(listed['id']))}",
            {"format": "metadata", "metadataHeaders": stamp_header, "fields": "payload(headers)"},
        )
        headers = message.get("payload", {}).get("headers", [])
        if any(
            h.get("name", "").lower() == stamp_header.lower() and h.get("value") == stamp
            for h in headers
        ):
            return str(listed["id"])
    return None


async def save_draft(
    http: httpx.AsyncClient,
    access_token: str,
    message: bytes,
    *,
    thread_id: str | None,
    replacing: DraftInMail | None = None,
) -> DraftInMail:
    """Save the email to the account's drafts; the draft as saved. With `replacing`, that draft is
    updated in place (drafts.update) while it still holds the message Atlas left in it; once
    Gmail no longer has it (sent or deleted) a new one is saved. Raises DraftChanged, saving
    nothing, when the user changed it since; ProviderError."""
    draft: Json = {"raw": _encoded(message)}
    if thread_id:
        draft["threadId"] = thread_id
    if replacing:
        path = f"/drafts/{segment(replacing.draft_id)}"
        try:
            now = await _get(
                http, access_token, path, {"format": "minimal", "fields": "message(id)"}
            )
        except ProviderError as error:
            if error.kind != "not_found":
                raise
        else:
            if now.get("message", {}).get("id") != replacing.version:
                raise DraftChanged
            body = {"id": replacing.draft_id, "message": draft}
            return _saved(
                await _put(http, access_token, path, body, params={"fields": "id,message(id)"})
            )
    return _saved(
        await _post(
            http, access_token, "/drafts", {"message": draft}, params={"fields": "id,message(id)"}
        )
    )


def _saved(draft: Json) -> DraftInMail:
    return DraftInMail(str(draft["id"]), str(draft.get("message", {}).get("id") or "") or None)


async def find_label(
    http: httpx.AsyncClient, access_token: str, name: str = ATLAS_LABEL
) -> str | None:
    """The id of the mailbox's label named `name` (case-insensitive), or None."""
    found = await _get(http, access_token, "/labels", {"fields": "labels(id,name)"})
    target = name.lower()
    for label in found.get("labels", []):
        if str(label.get("name", "")).lower() == target:
            return str(label["id"])
    return None


async def ensure_label(http: httpx.AsyncClient, access_token: str, name: str = ATLAS_LABEL) -> str:
    """The id of `name`, creating it when absent (re-listing on a 409 conflict)."""
    if existing := await find_label(http, access_token, name):
        return existing
    try:
        created = await _post(
            http,
            access_token,
            "/labels",
            {
                "name": name,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show",
            },
            params={"fields": "id"},
        )
    except ProviderError as error:
        if error.status == 409 and (existing := await find_label(http, access_token, name)):
            return existing
        raise
    return str(created["id"])


async def add_label(
    http: httpx.AsyncClient, access_token: str, message_id: str, label_id: str
) -> None:
    await _post(
        http,
        access_token,
        f"/messages/{segment(message_id)}/modify",
        {"addLabelIds": [label_id]},
        params={"fields": "id"},
    )


async def message_ids(
    http: httpx.AsyncClient,
    access_token: str,
    *,
    after: float,
    before: float | None,
    page_token: str | None,
    size: int,
) -> tuple[list[str], str | None]:
    """One page of the ids of messages received from `after` to before `before` (Unix
    seconds; spam and trash left out), newest first, and the next page's token (None after
    the last). Raises ProviderError."""
    within = f"after:{int(after)}" + (f" before:{int(before)}" if before is not None else "")
    params: Json = {"q": within, "maxResults": size, "fields": "nextPageToken,messages(id)"}
    if page_token:
        params["pageToken"] = page_token
    listed = await _get(http, access_token, "/messages", params)
    token = listed.get("nextPageToken")
    return [str(found["id"]) for found in listed.get("messages", [])], str(token) if token else None


async def added_since(
    http: httpx.AsyncClient,
    access_token: str,
    history_id: str,
    *,
    page_token: str | None,
    size: int,
) -> Added | None:
    """One page of the ids of messages added to the mailbox since `history_id`, oldest first
    (drafts, chats, spam and trash left out); None when Gmail no longer keeps history back to
    it (it keeps about a week). Raises ProviderError."""
    params: Json = {
        "startHistoryId": history_id,
        "historyTypes": "messageAdded",
        "maxResults": size,
        "fields": "nextPageToken,historyId,history(messagesAdded(message(id,labelIds)))",
    }
    if page_token:
        params["pageToken"] = page_token
    try:
        found = await _get(http, access_token, "/history", params)
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise
    ids: list[str] = []
    quiet: dict[str, str] = {}
    for record in found.get("history", []):
        for added in record.get("messagesAdded", []):
            labels = set(added["message"].get("labelIds", []))
            if not _NOT_READ & labels:
                ids.append(str(added["message"]["id"]))
            elif not labels & {"DRAFT", "CHAT"}:
                quiet[str(added["message"]["id"])] = next(
                    said for label, said in _QUIET.items() if label in labels
                )
    token = found.get("nextPageToken")
    return Added(
        list(dict.fromkeys(ids)),
        str(token) if token else None,
        str(found["historyId"]),
        list(quiet.items()),
    )


async def message_headers(
    http: httpx.AsyncClient, access_token: str, message_id: str, *, filed_away: bool = False
) -> MailHeaders | None:
    """A message's headers only, as reading takes them; None for a draft, a chat, spam, trash,
    or one deleted since it was listed. With `filed_away`, spam and trash are read too (to say
    they were passed over). Raises ProviderError."""
    try:
        message = await _get(
            http,
            access_token,
            f"/messages/{segment(message_id)}",
            {
                "format": "metadata",
                "metadataHeaders": list(READING_HEADERS),
                "fields": "id,threadId,internalDate,labelIds,payload(headers)",
            },
        )
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise
    left_out = _NOT_READ - (set(_QUIET) if filed_away else set())
    if left_out & set(message.get("labelIds", [])):
        return None
    headers = _headers(message)
    senders = _addresses(headers.get("from", ""))
    return MailHeaders(
        provider_id=str(message["id"]),
        message_id=headers.get("message-id", "").strip(),
        thread_id=str(message.get("threadId", "")),
        received=int(message.get("internalDate", 0)) / 1000,
        subject=headers.get("subject", ""),
        sender=senders[0] if senders else None,
        to=_addresses(headers.get("to", "")),
        cc=_addresses(headers.get("cc", "")),
        bcc=_addresses(headers.get("bcc", "")),
        list_unsubscribe=headers.get("list-unsubscribe", ""),
        list_id=headers.get("list-id", ""),
        precedence=headers.get("precedence", ""),
        auto_submitted=headers.get("auto-submitted", ""),
        service_reason=service_reason(headers),
        promotion="CATEGORY_PROMOTIONS" in message.get("labelIds", []),
        services_tab=bool(_SERVICES_TABS & set(message.get("labelIds", []))),
        authentication_results=_first(message, "authentication-results"),
    )


async def send_as_addresses(http: httpx.AsyncClient, access_token: str) -> list[str]:
    """Every address the account sends as, its own included. Raises ProviderError."""
    found = await _get(http, access_token, "/settings/sendAs", {"fields": "sendAs(sendAsEmail)"})
    return [str(entry["sendAsEmail"]) for entry in found.get("sendAs", [])]


async def send_as_options(http: httpx.AsyncClient, access_token: str) -> list[SendAs]:
    """Every verified address the account can send from, primary first. Raises ProviderError."""
    found = await _get(
        http,
        access_token,
        "/settings/sendAs",
        {"fields": "sendAs(sendAsEmail,displayName,isPrimary,verificationStatus,signature)"},
    )
    options: list[SendAs] = []
    for entry in found.get("sendAs", []):
        address = str(entry.get("sendAsEmail") or "").strip()
        if not address:
            continue
        is_primary = bool(entry.get("isPrimary"))
        status = str(entry.get("verificationStatus") or "").strip().lower()
        if not is_primary and status != "accepted":
            continue
        options.append(
            SendAs(
                email=address,
                display_name=str(entry.get("displayName") or "").strip(),
                is_primary=is_primary,
                signature=str(entry.get("signature") or "").strip(),
            )
        )
    options.sort(key=lambda option: not option.is_primary)
    return options


async def signature(http: httpx.AsyncClient, access_token: str, account: str) -> str:
    """The signature Gmail adds to the account's mail (HTML), from its own send-as address, else
    the primary one; "" for none. Raises ProviderError."""
    found = await _get(
        http,
        access_token,
        "/settings/sendAs",
        {"fields": "sendAs(sendAsEmail,isPrimary,signature)"},
    )
    entries: list[Json] = found.get("sendAs", [])
    own = [e for e in entries if str(e.get("sendAsEmail", "")).lower() == account.lower()]
    primary = [e for e in entries if e.get("isPrimary")]
    chosen = (own or primary or [{}])[0]
    return str(chosen.get("signature") or "").strip()


async def history_id(http: httpx.AsyncClient, access_token: str) -> str:
    """The mailbox's history id now: Gmail's marker for reading what changed since. Raises
    ProviderError."""
    return str((await _get(http, access_token, "/profile", {"fields": "historyId"}))["historyId"])


def _addresses(header: str) -> tuple[MailAddress, ...]:
    return tuple(
        MailAddress(address, name) for name, address in getaddresses([header]) if "@" in address
    )


async def _post(
    http: httpx.AsyncClient,
    access_token: str,
    path: str,
    body: Json,
    *,
    params: Json | None = None,
) -> Json:
    response = await http.post(
        _BASE + path, params=params, json=body, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.is_error:
        raise gmail_error(response)
    return response.json() if response.content else {}


async def _put(
    http: httpx.AsyncClient,
    access_token: str,
    path: str,
    body: Json,
    *,
    params: Json | None = None,
) -> Json:
    response = await http.put(
        _BASE + path, params=params, json=body, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.is_error:
        raise gmail_error(response)
    return response.json() if response.content else {}


def _encoded(message: bytes) -> str:
    return base64.urlsafe_b64encode(message).decode().rstrip("=")


async def _get(http: httpx.AsyncClient, access_token: str, path: str, params: Json) -> Json:
    response = await http.get(
        _BASE + path, params=params, headers={"Authorization": f"Bearer {access_token}"}
    )
    if response.is_error:
        raise gmail_error(response)
    return response.json() if response.content else {}


def _received(thread: Json) -> list[Json]:
    messages: list[Json] = thread.get("messages", [])
    kept = [m for m in messages if not _NOT_RECEIVED & set(m.get("labelIds", []))]
    return kept or messages


def _summary(thread: Json) -> ThreadSummary:
    messages = _received(thread)
    first, last = _headers(messages[0]), _headers(messages[-1])
    return ThreadSummary(
        thread_id=str(thread["id"]),
        subject=first.get("subject", ""),
        sender=last.get("from", ""),
        date=last.get("date", ""),
        messages=len(messages),
        unread=any("UNREAD" in message.get("labelIds", []) for message in messages),
        snippet=html.unescape(str(messages[-1].get("snippet", ""))),
        received=int(messages[-1].get("internalDate", 0)) / 1000,
    )


def _message(message: Json) -> MailMessage:
    headers = _headers(message)
    plain: list[str] = []
    marked_up: list[str] = []
    calendars: list[str] = []
    files: list[tuple[Json, Attachment]] = []
    for part in _parts(message.get("payload", {})):
        body = part.get("body", {})
        if part.get("mimeType") in _CALENDAR_TYPES and "data" in body:
            calendars.append(_decoded(body["data"], _charset(part)))
        if part.get("filename"):
            found = Attachment(
                name=str(part["filename"]),
                size=int(body.get("size", 0)),
                attachment_id=str(body.get("attachmentId", "")),
                mime_type=str(part.get("mimeType", "application/octet-stream")),
            )
            files.append((part, found))
        elif part.get("mimeType") == "text/plain" and "data" in body:
            plain.append(_decoded(body["data"], _charset(part)))
        elif part.get("mimeType") == "text/html" and "data" in body:
            marked_up.append(_decoded(body["data"], _charset(part)))
    marked = "\n".join(marked_up)
    shown = shown_inside(marked)
    attachments: list[Attachment] = []
    inside: list[InsidePicture] = []
    for part, found in files:
        content_id = _content_id(part)
        if content_id and content_id.lower() in shown:
            body = part.get("body", {})
            inside.append(
                InsidePicture(
                    content_id=content_id,
                    mime_type=found.mime_type,
                    attachment_id=found.attachment_id,
                    data=_decoded_bytes(body["data"]) if "data" in body else b"",
                )
            )
        else:
            attachments.append(found)
    text = (
        unwrap_hard_wrapped("\n".join(plain).strip())
        if plain
        else html_to_text(marked, link_addresses=True)
    )
    return MailMessage(
        message_id=str(message["id"]),
        sender=headers.get("from", ""),
        to=headers.get("to", ""),
        cc=headers.get("cc", ""),
        date=headers.get("date", ""),
        subject=headers.get("subject", ""),
        text=text,
        attachments=attachments,
        rfc_message_id=headers.get("message-id", "").strip(),
        html=marked,
        inside=inside,
        draft="DRAFT" in message.get("labelIds", []),
        authentication=_first(message, "authentication-results"),
        calendar=calendars[0] if calendars else "",
    )


# The types an invitation's calendar part is sent as: Google's own beside the HTML, and the
# invite.ics some senders attach alone, when Gmail gives its bytes with the message.
_CALENDAR_TYPES = frozenset({"text/calendar", "application/ics"})


def _content_id(part: Json) -> str:
    headers: list[Json] = part.get("headers", [])
    for header in headers:
        if str(header.get("name", "")).lower() == "content-id":
            return str(header.get("value", "")).strip().strip("<>").strip()
    return ""


_CHARSET = re.compile(r"""charset\s*=\s*["']?([\w.:-]+)""", re.IGNORECASE)


def _charset(part: Json) -> str:
    headers: list[Json] = part.get("headers", [])
    for header in headers:
        named = str(header.get("name", "")).lower() == "content-type"
        if named and (found := _CHARSET.search(str(header.get("value", "")))):
            return found.group(1)
    return "utf-8"


def _parts(part: Json) -> list[Json]:
    children: list[Json] = part.get("parts", [])
    if not children:
        return [part]
    return [leaf for child in children for leaf in _parts(child)]


def _first(message: Json, name: str) -> str:
    """The topmost header called `name` ("" for none): the one the receiving server added, where
    a header can appear more than once and the sender can forge those below."""
    headers: list[Json] = message.get("payload", {}).get("headers", [])
    return next((str(h["value"]) for h in headers if str(h["name"]).lower() == name), "")


def _headers(message: Json) -> dict[str, str]:
    headers: list[Json] = message.get("payload", {}).get("headers", [])
    return {str(header["name"]).lower(): str(header["value"]) for header in headers}


def _decoded(data: str, charset: str = "utf-8") -> str:
    try:
        return _decoded_bytes(data).decode(charset, "replace")
    except LookupError:
        return _decoded_bytes(data).decode("utf-8", "replace")


def _decoded_bytes(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _midnight(day: date, zone: tzinfo) -> int:
    return int(datetime.combine(day, time(), tzinfo=zone).timestamp())


def _quoted(value: str) -> str:
    return f'"{value}"' if " " in value else value
