"""Email tools for chat: `SearchEmailThreads` across every connected mailbox, `ReadEmailThread` as
plain text, each of the user's unsent drafts in it saying so."""

import asyncio
import json
from dataclasses import replace
from datetime import date, datetime, tzinfo
from email.utils import getaddresses
from typing import Any

import httpx
from pydantic import BaseModel, Field

from atlas import mail_evidence, mail_times
from atlas.config import rep_timezone
from atlas.connections import mail
from atlas.connections.reach import NO_EMAIL, NotConnected, Reach, not_allowed
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_types import UNSENT_DRAFT, MailMessage, SearchFields, ThreadSummary
from atlas.source_refs import record_source
from atlas.store import related_work
from atlas.store import rolodex_to_read as to_read
from atlas.store.connections import PROVIDER_NAMES
from atlas.text_security import redact
from atlas.tools import step_words
from atlas.tools.arguments import count, text
from atlas.tools.connected import reach_from, reachable_from
from atlas.tools.registry import (
    Account,
    InARun,
    JsonObject,
    Step,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.saved import saved_whole

_MESSAGE_CHARS = 8_000
_THREAD_CHARS = 32_000
_DEFAULT_RESULTS, _MAX_RESULTS = 10, 25


async def email_search(args: JsonObject, context: ToolContext) -> str:
    connected = reachable_from(context, "mail")
    if not connected:
        return tool_error(NO_EMAIL)
    reaches = [reach for reach in connected if reach.allows("mail")]
    if not reaches:
        return tool_error(not_allowed(connected, "mail"))
    try:
        fields = SearchFields(
            sender=text(args, "from"),
            to=text(args, "to"),
            subject=text(args, "subject"),
            words=text(args, "words"),
            after=_day(args, "after"),
            before=_day(args, "before"),
            unread=args.get("unread") is True,
            has_attachment=args.get("has_attachment") is True,
            native=text(args, "query"),
        )
    except ValueError:
        return tool_error("Give dates as YYYY-MM-DD.")
    limit = count(args, "max_results", _DEFAULT_RESULTS, at_most=_MAX_RESULTS)
    searched = await asyncio.gather(*(_search(reach, fields, limit) for reach in reaches))
    if all(isinstance(threads, str) for _, threads in searched) and len(searched) == 1:
        return tool_error(str(searched[0][1]))
    found = [
        (reach, thread)
        for reach, threads in searched
        if not isinstance(threads, str)
        for thread in threads
    ]
    found.sort(key=lambda pair: pair[1].received, reverse=True)
    problems = [
        f"{reach.account}: {threads}" for reach, threads in searched if isinstance(threads, str)
    ]
    zone = rep_timezone()
    shown = found[:limit]
    for reach, thread in shown:
        record_source(
            connection_id=reach.connection.id,
            provider=reach.connection.provider,
            account=reach.account,
            resource=thread.thread_id,
        )
    result: dict[str, Any] = {
        "threads": [_listed(reach, thread, zone) for reach, thread in shown],
        "times_in": mail_times.times_in(zone),
        "message": search_found_message(len(shown), filtered=is_filtered(fields)),
    }
    if problems:
        result["problems"] = problems
    return json.dumps(result, ensure_ascii=False)


# Gmail allows a user 6,000 quota units a minute and charges 120 for a whole thread
# (https://developers.google.com/workspace/gmail/api/reference/quota): this many take a third.
_SIDE_BY_SIDE_A_MINUTE = 16


async def email_read_thread(args: JsonObject, context: ToolContext) -> str:
    thread_id = text(args, "thread_id")
    if thread_id is None:
        return tool_error("thread_id is required: take it from SearchEmailThreads.")
    try:
        reach = reach_from(context, text(args, "account"), "mail")
        if not reach.allows("mail"):
            return tool_error(not_allowed([reach], "mail"))
        reach = replace(reach, turn=context.run_state.turn)
        await reach.beside_others(a_minute=_SIDE_BY_SIDE_A_MINUTE)
        thread = await mail.read_thread(reach, thread_id)
    except (NotConnected, ProviderError) as error:
        return tool_error(str(error))
    except httpx.HTTPError:
        return tool_error("The mail service didn't answer. Try again in a moment.")
    record_source(
        connection_id=reach.connection.id,
        provider=reach.connection.provider,
        account=reach.account,
        resource=thread.thread_id,
    )
    if context.run_state.task is not None and context.run_state.task.toolset == "rolodex_reading":
        to_read.thread_read(
            context.database, context.run_state.task.id, reach.connection.id, thread.thread_id
        )
    latest = args.get("latest")
    messages = (
        thread.messages[-latest:] if isinstance(latest, int) and latest > 0 else thread.messages
    )
    each = min(_MESSAGE_CHARS, _THREAD_CHARS // max(1, len(messages)))
    zone, now = rep_timezone(), context.clock()
    read = [_read(message, reach.account, each, zone, now) for message in messages]
    note = _read_note(len(messages), len(thread.messages), sum(m.draft for m in messages))
    result: JsonObject = {
        "account": reach.account,
        "thread_id": thread.thread_id,
        "subject": thread.subject,
        "times_in": mail_times.times_in(zone),
        "messages": read,
    }
    result |= related_work.about(
        context.database,
        connection_id=reach.connection.id,
        thread=thread.thread_id,
        people=[
            address
            for _, address in getaddresses(
                [h for m in thread.messages for h in (m.sender, m.to, m.cc)]
            )
            if address.lower() != reach.account.lower()
        ],
        zone=zone,
    )
    if any(len(message.text) > each for message in messages):
        note += " Some messages were cut to fit; read fewer with latest=N to see more of each."
        whole = "\n\n---\n\n".join(_whole(message, reach.account, zone) for message in messages)
        result |= saved_whole(context, f"email {thread.subject} {thread.thread_id}", whole)
    return json.dumps({**result, "message": note}, ensure_ascii=False)


def _of_a_gmail_that_answers(args: JsonObject, context: ToolContext) -> bool:
    """Gmail threads are read side by side until Gmail is busy. Outlook's never: Microsoft allows an
    app four requests at once per mailbox, and reading one Outlook thread sends one per message."""
    try:
        reach = reach_from(context, text(args, "account"), "mail")
    except NotConnected:
        return False
    return reach.connection.provider == "google" and not reach.busy_lately


async def _search(
    reach: Reach, fields: SearchFields, limit: int
) -> tuple[Reach, list[ThreadSummary] | str]:
    try:
        return reach, await mail.search(reach, fields, limit=limit)
    except ProviderError as error:
        return reach, str(error)
    except httpx.HTTPError:
        return reach, f"{PROVIDER_NAMES[reach.connection.provider]} didn't answer."


def _listed(reach: Reach, thread: ThreadSummary, zone: tzinfo | None) -> JsonObject:
    return {
        "account": reach.account,
        "thread_id": thread.thread_id,
        "subject": thread.subject,
        "from": thread.sender,
        "date": mail_times.date_shown(thread.date, zone),
        "messages": thread.messages,
        "unread": thread.unread,
        "snippet": thread.snippet,
    }


def _read(
    message: MailMessage, account: str, limit: int, zone: tzinfo | None, now: datetime
) -> JsonObject:
    read: JsonObject = {"message_id": message.message_id}
    if message.draft:
        read["draft"] = UNSENT_DRAFT
    read |= {
        "from": message.sender,
        "sender_check": mail_evidence.sender_check(message, account),
        "to": message.to,
    }
    if message.cc:
        read["cc"] = message.cc
    read |= {
        "date": mail_times.date_shown(message.date, zone),
        "text": _cut(message.text, limit),
        "attachments": [
            {"name": a.name, "size": a.size, "attachment_id": a.attachment_id}
            for a in message.attachments
        ],
    }
    if (invitation := mail_times.invitation_shown(message.calendar, zone, now)) is not None:
        read["invitation"] = invitation
    return read


def _whole(message: MailMessage, account: str, zone: tzinfo | None) -> str:
    draft = f"{UNSENT_DRAFT}\n" if message.draft else ""
    checked = f"Sender check: {mail_evidence.sender_check(message, account)}\n"
    cc = f"Cc: {message.cc}\n" if message.cc else ""
    sent = mail_times.date_shown(message.date, zone)
    return (
        f"{draft}From: {message.sender}\n{checked}To: {message.to}\n{cc}Date: {sent}\n\n"
        f"{message.text}"
    )


def _cut(text: str, limit: int) -> str:
    text = redact(text)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[Cut: {len(text) - limit} more characters.]"


def is_filtered(fields: SearchFields) -> bool:
    return bool(
        fields.sender
        or fields.to
        or fields.subject
        or fields.words
        or fields.after
        or fields.before
        or fields.unread
        or fields.has_attachment
        or fields.native
    )


def search_found_message(count: int, *, filtered: bool = False) -> str:
    if count == 0:
        if not filtered:
            return "Found no threads."
        return (
            "Found no threads. One empty search does not mean the email is missing: before "
            "concluding it is not in the mailbox, broaden the search by dropping narrow filters "
            "(subject, dates, extra keywords) or call SearchEmailThreads with no filters "
            "(max_results=25) to list the newest threads and inspect them by sender and subject."
        )
    return "Found 1 thread." if count == 1 else f"Found {count} threads."


def _read_note(read: int, total: int, drafts: int) -> str:
    if read < total:
        note = f"Read the latest {read} of {total} messages"
    else:
        note = "Read 1 message" if total == 1 else f"Read {total} messages"
    if drafts:
        drafted = "an unsent draft" if drafts == 1 else "unsent drafts"
        note += f" ({drafted})" if read == 1 else f", {drafts} of them {drafted}"
    return note + "."


def _day(args: JsonObject, name: str) -> date | None:
    value = text(args, name)
    return date.fromisoformat(value) if value else None


class SearchEmailThreadsParams(BaseModel):
    sender: str | None = Field(default=None, alias="from", description="Sender's address or name.")
    to: str | None = Field(default=None, description="Recipient's address or name.")
    subject: str | None = Field(default=None, description="Words in the subject.")
    words: str | None = Field(default=None, description="Words anywhere in the email.")
    after: str | None = Field(
        default=None, description="Only email on or after this day (YYYY-MM-DD)."
    )
    before: str | None = Field(default=None, description="Only email before this day (YYYY-MM-DD).")
    unread: bool | None = Field(default=None, description="Only unread email.")
    has_attachment: bool | None = Field(default=None, description="Only email with attachments.")
    query: str | None = Field(
        default=None,
        description="More search words in the mailbox's own syntax, such as Gmail's"
        " label:clients or in:sent.",
    )
    max_results: int | None = Field(
        default=None,
        description=f"How many threads at most (1-{_MAX_RESULTS}, default {_DEFAULT_RESULTS}).",
    )


class ReadEmailThreadParams(BaseModel):
    account: str | None = Field(
        default=None,
        description="The account the thread is in, as SearchEmailThreads labels it."
        " Needed when more than one is connected.",
    )
    thread_id: str = Field(description="The thread's id from SearchEmailThreads.")
    latest: int | None = Field(default=None, description="Read only the newest N messages.")


_SEARCH_SCHEMA: JsonObject = schema_from_model(
    "Search the user's email in every connected mailbox. Returns matching threads, newest"
    " first, each labelled with the account it is in, its sender, date and opening words."
    " The fields combine: every one given must match. Omit all filters to list the newest"
    " threads in the mailbox. Not for reading a whole thread: call"
    " ReadEmailThread with its account and thread_id.",
    SearchEmailThreadsParams,
)

_READ_SCHEMA: JsonObject = schema_from_model(
    "Read one email thread. Returns its subject and every message, oldest first, as plain"
    " text with its sender, its sender_check (whether the receiving mail server confirmed"
    " who sent it), recipients, date and attachments; a draft the user saved and"
    " never sent says so; and any cards or Open items already waiting about the thread or its"
    " people. Long threads are cut to fit; read fewer with latest. Not for an attachment's"
    " words: read one with ReadConnectedFile, by message_id and attachment_id.",
    ReadEmailThreadParams,
)

register(
    "SearchEmailThreads",
    _SEARCH_SCHEMA,
    email_search,
    needs=Account("mail"),
    namespace="email",
    step=Step(("search", "your mail"), about=step_words.searched("your mail")),
    row=("Search email", "reads"),
)
register(
    "ReadEmailThread",
    _READ_SCHEMA,
    email_read_thread,
    needs=Account("mail"),
    namespace="email",
    step=("read", "an email thread"),
    in_a_run=InARun(side_by_side=_of_a_gmail_that_answers),
    row=("Read email", "reads"),
)
