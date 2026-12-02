"""Checked first-discovery publication: current quoted mail, no questions, three normal cards."""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parseaddr
from typing import cast

import httpx

from atlas import config, mail_evidence
from atlas.authority import AuthorityChanged
from atlas.connections import mail, mail_reading
from atlas.connections.reach import NotConnected, Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.mail_types import MailHeaders, MailMessage, MailThread
from atlas.source_refs import record_source
from atlas.store import first_discovery as discovery
from atlas.store import left_out, open_items, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import OPEN_ITEM_MONITORING
from atlas.tools import proactive_result
from atlas.tools.connected import selected_connection
from atlas.tools.registry import Account, JsonObject, ToolContext, register, tool_error

# How long the conversation's reads may take before the finding is left for another candidate.
_READ_WITHIN_S = 30


@dataclass(frozen=True)
class _Evidence:
    """The finding's conversation and message as they are now, its quote in the message's own
    words, and what was put right in the model's citation on the way (said back to it)."""

    thread: MailThread
    message: MailMessage
    header: MailHeaders
    quote: str
    own: list[str]
    put_right: list[str]


async def publish(args: JsonObject, context: ToolContext) -> str:
    """Only the admitted discovery task may publish; validate again after every awaited read."""
    task = context.task
    batch = discovery.for_task(context.database, task.id) if task else None
    if task is None or task.toolset != "first_discovery" or batch is None:
        return tool_error("Only the admitted initial-discovery task can publish a finding.")
    try:
        reach = selected_connection(context, "mail", batch.connection_id)
        async with asyncio.timeout(_READ_WITHIN_S):
            found = await _evidence(reach, context, batch, args)
        if context.authority_guard:
            context.authority_guard()
        if not tasks.owned(context.database, task, now=context.clock().timestamp()):
            return tool_error("The discovery task no longer owns this work.")
        if isinstance(found, str):
            return tool_error(found)
        changed = _changed(context, reach.account, batch, found.thread)
        if changed:
            return tool_error(changed)
        message = found.message
        args = {
            **args,
            "thread_id": found.thread.thread_id,
            "message_id": message.message_id,
            "quote": found.quote,
        }
        refusal = _qualifies(
            args, context, found.thread, message.message_id, found.header.received, found.own
        )
        if refusal:
            return tool_error(refusal)
        link = await mail.link(reach, message.message_id)
        if context.authority_guard:
            context.authority_guard()
    except (ProviderError, TimeoutError, AuthorityChanged, httpx.HTTPError, NotConnected) as error:
        said = _unavailable(error)
        with transaction(context.database):
            discovery.problem(
                context.database, batch.connection_id, said, context.clock().timestamp()
            )
        return tool_error(
            "Current discovery evidence is unavailable; try another candidate. " + said
        )
    record_source(
        connection_id=reach.connection.id,
        provider=reach.connection.provider,
        account=reach.account,
        resource=found.thread.thread_id,
    )
    key = message.rfc_message_id or discovery.message_key(
        context.database, batch.connection_id, message.message_id
    )
    kind = cast(discovery.Kind, args["kind"])
    finding = discovery.Finding(
        discovery.identity(key, found.quote, kind),
        task.id,
        batch.connection_id,
        found.thread.thread_id,
        message.message_id,
        kind,
        found.quote,
        context.clock().timestamp(),
        None,
        key,
        str(args.get("outcome_id", "")),
    )
    return _said_back(_deliver(args, context, finding, link), found.put_right)


def _unavailable(error: Exception) -> str:
    """What went wrong reading the evidence; a timeout says so (it carries no words of its own)."""
    if isinstance(error, TimeoutError) and not str(error):
        return f"Reading the conversation took longer than {_READ_WITHIN_S} seconds."
    return str(error)


async def _evidence(
    reach: Reach, context: ToolContext, batch: discovery.Batch, args: JsonObject
) -> _Evidence | str:
    """The cited conversation and message as they are now, put right where the citation is near
    enough: the message's own conversation for a thread outside the batch, any conversation of
    the mailbox's month first discovery reads, the message of the thread that says the quote, and
    the quote in its message's own spacing. Otherwise a refusal's words, naming the batch."""
    put_right: list[str] = []
    thread_id, message_id = str(args["thread_id"]), str(args["message_id"])
    header = await mail_reading.message(reach, message_id)
    if thread_id not in batch.threads and header and header.thread_id in batch.threads:
        put_right.append(f"Cited its message's own conversation, {header.thread_id}.")
        thread_id = header.thread_id
    if thread_id not in batch.threads and not discovery.listed(
        context.database, batch.connection_id, thread_id
    ):
        return (
            f"{thread_id} isn't among the conversations of the last {discovery.WINDOW_DAYS} days "
            "first discovery reads (mail a list or a machine sent is left out). "
            + _batch_words(batch)
        )
    thread = await mail.read_thread(reach, thread_id)
    own = await mail_reading.available_addresses(reach)
    quote = str(args["quote"]).strip()
    sent = thread.sent()
    cited = next((m for m in sent if m.message_id == message_id), None)
    held = [
        (m, words)
        for m in ([cited] if cited else []) + sent
        if (words := mail_evidence.words_in(quote, m.text))
    ]
    if not held:
        if cited is None:
            return f"Message {message_id} isn't in conversation {thread_id} now. " + _batch_words(
                batch
            )
        return (
            "Quote the current source message literally; reread it before publishing. Its words "
            "now begin: " + json.dumps(cited.text[:300], ensure_ascii=False)
        )
    message, words = held[0]
    if message is not cited:
        put_right.append(f"Cited message {message.message_id}, which says the quote.")
    if words != quote:
        put_right.append("Quoted the message in its own spacing.")
    if message.message_id != message_id:
        header = await mail_reading.message(reach, message.message_id)
    if header is None:
        return (
            "That message is in the bin or spam now: the user put it away, so it is no finding. "
            + _batch_words(batch)
        )
    if header.thread_id != thread.thread_id:
        return "The quoted message is no longer present in that conversation."
    return _Evidence(thread, message, header, words, own, put_right)


def _batch_words(batch: discovery.Batch) -> str:
    return (
        "This batch's conversations: " + ", ".join(batch.threads) + ". Choose a finding in one of "
        "them, or finish quietly if none qualifies."
    )


def _changed(
    context: ToolContext, account: str, batch: discovery.Batch, thread: MailThread
) -> str | None:
    """The refusal's words when the conversation changed since this batch read it."""
    signature = mail_evidence.fingerprint(thread)
    previous = context.database.execute(
        "SELECT read_signature FROM discovery_threads WHERE connection_id=? AND thread_id=?",
        (batch.connection_id, thread.thread_id),
    ).fetchone()
    if not (previous and previous[0] and previous[0] != signature):
        return None
    with transaction(context.database):
        context.database.execute(
            "UPDATE discovery_threads SET read_signature=? WHERE connection_id=? AND thread_id=?",
            (signature, batch.connection_id, thread.thread_id),
        )
    current = mail_evidence.snapshot(
        thread, account=account, zone=config.rep_timezone(), now=context.clock()
    )
    return (
        "This conversation changed while you researched it. Reassess the current words before "
        "publishing: " + json.dumps(current)
    )


def _said_back(result: str, put_right: list[str]) -> str:
    """The card's result, with what was put right in the citation, so the model learns it."""
    answered = json.loads(result)
    if not put_right or not isinstance(answered, dict) or "error" in answered:
        return result
    return json.dumps({**answered, "put_right": put_right}, ensure_ascii=False)


def _deliver(
    args: JsonObject,
    context: ToolContext,
    finding: discovery.Finding,
    link: str | None,
) -> str:
    forwarded: JsonObject = {
        name: args[name]
        for name in ("title", "text", "category", "reason", "intent", "prepared_files")
        if name in args
    }
    forwarded["evidence"] = [finding.quote]
    forwarded["open_item"] = finding.outcome_id
    forwarded["optional_opportunity"] = finding.kind == "stalled"
    forwarded["opportunity_key"] = "first-discovery:" + finding.identity
    if link:
        quoted = "\n".join("> " + line for line in finding.quote.splitlines())
        forwarded["text"] += "\n\n[Read conversation](" + link + ")\n\n" + quoted
    with transaction(context.database):
        if not discovery.delivered(
            context.database,
            finding,
        ):
            return tool_error(
                "This finding was delivered already, or the three-finding ceiling is reached."
            )
        result = proactive_result.publish(forwarded, context)
        if "error" in json.loads(result):
            # Keep evidence retryable without consuming one of the successful deliveries.
            discovery.unpublish(context.database, finding.identity)
        return result


def _qualifies(
    args: JsonObject,
    context: ToolContext,
    thread: MailThread,
    message_id: str,
    received: float,
    addresses: list[str],
) -> str | None:
    # The user's unsent drafts are nobody's words yet: neither a request answered nor a promise.
    sent = thread.sent()
    message = next(m for m in sent if m.message_id == message_id)
    own_addresses = {address.lower() for address in addresses}
    own = parseaddr(message.sender)[1].lower() in own_addresses
    kind = args["kind"]
    own_batch = discovery.for_task(context.database, context.task.id) if context.task else None
    message_key = message.rfc_message_id or (
        discovery.message_key(context.database, own_batch.connection_id, message_id)
        if own_batch
        else ""
    )
    normalized = " ".join(str(args["quote"]).lower().split())
    for found in discovery.findings(context.database):
        previous = " ".join(found.quote.lower().split())
        if found.message_key == message_key and (previous in normalized or normalized in previous):
            return "This obligation already has a discovery card; follow its existing outcome."
    outcome_error = _outcome_refusal(args, context, own_batch, thread.thread_id)
    if outcome_error:
        return outcome_error
    batch = own_batch
    if batch and discovery.owned_mail(
        context.database, batch.connection_id, thread.thread_id, message_id, message.sender
    ):
        return "An accepted mail workflow owns this conversation; pursue another discovery."
    if (kind == "promise") != own:
        return (
            "Own promises need the user's words; requests and buyer interest "
            "need the other party's words."
        )
    others = [
        parseaddr(m.sender)[1].lower()
        for m in sent
        if parseaddr(m.sender)[1].lower() not in own_addresses
    ]
    excluded = {p.email.lower() for p in left_out.left_out_people(context.database) if p.email}
    if excluded.intersection(others):
        return "This person is Left out; pursue another discovery."
    if kind != "promise":
        index = next(i for i, m in enumerate(sent) if m.message_id == message_id)
        if any(parseaddr(m.sender)[1].lower() in own_addresses for m in sent[index + 1 :]):
            return (
                "The user has written after this request. Reassess the current "
                "conversation before claiming it unanswered."
            )
    due = args.get("due_at")
    if due:
        deadline_quote = str(args.get("deadline_quote", ""))
        if not mail_evidence.words_in(deadline_quote, message.text):
            return "An explicit deadline needs a literal deadline_quote from the source message."
        try:
            deadline = datetime.fromisoformat(str(due))
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=config.rep_timezone() or UTC)
        except ValueError:
            return "Use an ISO date-time for due_at, with the user's time zone."
        if deadline.timestamp() > context.clock().timestamp() and not args.get("urgent"):
            return (
                "This deadline is not overdue; only a supported urgent need can surface it early."
            )
    elif not args.get("urgent") and _business_days(received, context.clock()) < 2:
        return (
            "Allow two business days for an undated request unless its actual words show urgency."
        )
    return None


def _outcome_refusal(
    args: JsonObject, context: ToolContext, batch: discovery.Batch | None, thread: str
) -> str | None:
    identifier = args.get("outcome_id")
    if not identifier:
        return (
            "Retain this researched outcome in Open items first and reuse its id for the same goal."
        )
    item = open_items.get(context.database, str(identifier))
    if item is None or batch is None:
        return "Use the retained Open item id for this outcome."
    if item.status != "open" or item.monitoring in OPEN_ITEM_MONITORING.group("inactive"):
        return "This outcome was handled or paused; pursue another discovery."
    sources: list[dict[str, str]] = json.loads(item.sources_json)
    if not any(
        discovery.same_account(
            context.database, str(ref.get("connection_id", "")), batch.connection_id
        )
        and ref.get("resource") == thread
        for ref in sources
    ):
        if context.task is None or item.origin_task_id != context.task.id:
            return (
                "The Open item must retain this exact conversation as evidence: name it on the "
                f"item's Sources line ({thread})."
            )
        # This run's own item, about a conversation just read again and quoted: it keeps it.
        source = {"source": "mail.thread", "connection_id": batch.connection_id, "resource": thread}
        try:
            open_items.change(
                context.database,
                item.id,
                item.revision,
                {"source_refs": [*sources, source]},
                evidence=str(args["quote"]),
                task_id=context.task.id,
                now=context.clock().timestamp(),
            )
        except ValueError as error:
            return f"The Open item must retain this exact conversation as evidence: {error}"
    if any(f.outcome_id == item.id for f in discovery.findings(context.database)):
        return "This outcome already has a discovery; retain its existing card."
    return None


def _business_days(received: float, now: datetime) -> int:
    zone = config.rep_timezone() or UTC
    cursor = datetime.fromtimestamp(received, zone) + timedelta(days=1)
    here, count = now.astimezone(zone), 0
    while cursor <= here:
        count += cursor.weekday() < 5
        cursor += timedelta(days=1)
    return count


register(
    "PublishFirstDiscovery",
    {
        "description": "Publish one valuable initial discovery as a normal Atlas card. Choose "
        "the most urgent supported request, own overdue promise or engaged buyer's stalled step "
        "in the current batch. Read latest relevant context and Open items first. Deliver useful "
        "information or privately prepared work; never ask for missing files or background, "
        "invent an attachment, claim an unanswered cold pitch is buying interest, or publish a "
        "blocked-task placeholder. Quote a specific source message literally. Use an explicit "
        "quoted deadline when available; otherwise normally allow two business days. If nothing "
        "qualifies, finish quietly without calling this tool. Not for a later finding: after the "
        "first, use PublishResultCard. This ends the run and returns whether the card reaches "
        "the user now, or why it was refused.",
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "title": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 90,
                    "description": (
                        "Required. The card's heading: the person or thing first, one clause."
                    ),
                },
                "text": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 10000,
                    "description": "Required. What was found and what Atlas prepared.",
                },
                "category": {
                    "type": "string",
                    "enum": ["grow", "save", "answer"],
                    "description": (
                        "Required. grow, save or answer, for the outcome the evidence supports."
                    ),
                },
                "reason": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 1000,
                    "description": "Required. Why that category, in a sentence.",
                },
                "kind": {
                    "type": "string",
                    "enum": ["request", "promise", "stalled"],
                    "description": (
                        "Required. request (someone asked), promise (the "
                        "user owes) or stalled (a buyer's stalled step)."
                    ),
                },
                "thread_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 500,
                    "description": "Required. The source message's thread id.",
                },
                "message_id": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 500,
                    "description": "Required. The source message's id.",
                },
                "quote": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 1000,
                    "description": ("Required. The source message's words, quoted exactly."),
                },
                "urgent": {
                    "type": "boolean",
                    "description": ("Required. Whether it can't wait for the user's next look."),
                },
                "due_at": {
                    "type": "string",
                    "maxLength": 60,
                    "description": "When it is due, as an ISO date or time.",
                },
                "deadline_quote": {
                    "type": "string",
                    "maxLength": 1000,
                    "description": (
                        "The words in the message that set the deadline, when it set one."
                    ),
                },
                "outcome_id": {
                    "type": "string",
                    "maxLength": 100,
                    "description": "Retained Open item id, the item the card belongs to. Reuse its "
                    "identity for the same goal. "
                    "Save researched evidence before preparation; required for every finding, "
                    "including information-only results.",
                },
                "intent": {
                    "type": "string",
                    "enum": ["result", "prepared_action"],
                    "description": (
                        "result when nothing waits on the user; "
                        "prepared_action when a prepared card does."
                    ),
                },
                "prepared_files": {
                    "type": "array",
                    "maxItems": 8,
                    "items": {"type": "string"},
                    "description": "The ids of files this work made.",
                },
            },
            "required": [
                "title",
                "text",
                "category",
                "reason",
                "kind",
                "thread_id",
                "message_id",
                "quote",
                "urgent",
                "outcome_id",
            ],
        },
    },
    publish,
    ends_run=True,
    needs=Account("mail"),
    namespace="atlas",
    step=("prepare", "a useful finding"),
    row=None,
)
