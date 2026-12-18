"""How approvals carries out each kind of approved card, one `Carrying` per kind."""

import logging
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, assert_never, cast

import httpx

from atlas.approvals import (
    app_launches,
    card_files,
    checked_sends,
    cost_cards,
    crm_changes,
    finance_cards,
    launch_cards,
    lesson_offers,
    link_purchases,
    purchases,
    ramp_purchases,
    result_links,
    rule_changes,
    screen_lease_start,
    site_sends,
    skill_suggestions,
    text_files,
    vault_purchases,
)
from atlas.approvals.approval_authority import CardRefused
from atlas.approvals.card_endings import finish
from atlas.approvals.checkouts import Paid
from atlas.approvals.finance_cards import Changed
from atlas.approvals.launch_cards import Sent
from atlas.approvals.spent import Spent
from atlas.card_kinds import KINDS, CardKind, facts
from atlas.connections import campaign_threads, file_sources, mail, slack_sends
from atlas.connections import crm_changes as crm_proposals
from atlas.connections.calendar import change_calendar
from atlas.connections.reach import Reach, Using, reach_by_id
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.integrations import api_call, api_request_identity, provider_catalogues
from atlas.integrations.errors import AuthorityChanged, ProviderError, may_have_done
from atlas.integrations.mail_types import Outgoing
from atlas.store import campaign_bounces, campaign_cards
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_recipients import one_address, recipients
from atlas.store.left_out import left_out_among, refusal

logger = logging.getLogger(__name__)

UNKNOWN = "Atlas can't tell whether it went: check your Sent folder."
UNKNOWN_SLACK = "Atlas can't tell whether it went: check the conversation in Slack."
UNKNOWN_CHANGE = "Atlas can't tell whether it was done: check before trying again."
UNKNOWN_NOTE = "Atlas can't tell whether it was added: check the note in Notes."
UNKNOWN_TEXT = "Atlas can't tell whether it went: check the conversation in Messages."
STILL_RATE_LIMITING = "is still rate limiting, so nothing was sent. Try again in a few minutes."
# Gmail takes up to 25 MB a message, encoding included.
MAX_ATTACHED = 24 * 1024 * 1024
_DEVICE_WITHIN_S = 30

type Route = Callable[[Card, Using, Devices], Awaitable[Card]]
# Raises CardRefused, in the user's words, for an edit the card can't take.
type CheckEdits = Callable[[Card, JsonObject, Mapping[str, Any]], JsonObject]


async def _waits_for_nothing(_card: Card, _using: Using) -> None:
    return None


async def _holds_nothing(_card: Card, _using: Using) -> None:
    return None


def _account_disconnected(card: Card) -> str:
    return f"{card.account} was disconnected, so nothing was sent."


def _as_edited(_card: Card, payload: JsonObject, _edits: Mapping[str, Any]) -> JsonObject:
    return payload


@dataclass(frozen=True, kw_only=True)
class Carrying:
    """How one kind of approved card is carried out. `waits_for` runs before its authority is
    checked; `unknown` and `disconnected` are what it says when cut off or its connection was
    removed; `release` never raises; `let_go` is None when dismissing it let nothing go."""

    route: Route
    waits_for: Callable[[Card, Using], Awaitable[None]] = _waits_for_nothing
    unknown: str = UNKNOWN_CHANGE
    disconnected: Callable[[Card], str] = _account_disconnected
    release: Callable[[Card, Using], Awaitable[None]] = _holds_nothing
    let_go: Callable[[Card], str | None] = lambda _card: None
    checked_edits: CheckEdits = _as_edited


@dataclass(frozen=True)
class _Done:
    result_id: str
    link: str | None = None
    problem: str | None = None


_MAILBOXES = {"Google": "Gmail", "Microsoft": "Outlook"}


def idempotency_key_for(card_id: str) -> str:
    """Deterministic idempotency key bound to one approval card across retries."""
    return f"atlas-card-{card_id}"


def taking_the_send(card: Card, provider: str) -> str:
    """The send's taker as the user knows it: the mailbox ("Gmail", "Outlook") for an email, else
    the provider."""
    return _MAILBOXES.get(provider, provider) if card.kind == "email.send" else provider


def _through_connection(
    carry: Callable[[Card, Reach, Using], Awaitable[Card]],
    *,
    first: Callable[[Card, Using], Awaitable[str | None]] | None = None,
) -> Route:
    async def route(card: Card, using: Using, _devices: Devices) -> Card:
        if facts(card.kind).writes_to_people and (
            held := left_out_among(recipients(card.kind, card.payload, card.account))
        ):
            return finish(card, using, "failed", problem=refusal(*held[0]))
        if card.kind == "email.send" and (
            bounced := campaign_bounces.bounced_among(
                using.database, recipients(card.kind, card.payload, card.account)
            )
        ):
            return finish(card, using, "failed", problem=campaign_bounces.refusal(bounced))
        if first is not None and (problem := await first(card, using)):
            return finish(card, using, "failed", problem=problem)
        reach = reach_by_id(using, card.connection_id) if card.connection_id else None
        if reach is None:
            return finish(card, using, "failed", problem=carrying(card.kind).disconnected(card))
        return await carry(card, reach, using)

    return route


def _by_its_module(
    carry_out: Callable[
        [Card, Reach, sqlite3.Connection], Awaitable[Spent | Sent | Changed | Paid]
    ],
) -> Route:
    async def carry(card: Card, reach: Reach, using: Using) -> Card:
        with api_request_identity.exact_call(card.id, reach.connection.id):
            done = await carry_out(card, reach, using.database)
        logger.info("executed a %s card: %s", card.kind, done.status)
        return finish(card, using, done.status, problem=done.problem, outcome=done.outcome)

    return _through_connection(carry)


def _by_provider(
    call: Callable[[Card, Reach], Awaitable[_Done]],
    *,
    first: Callable[[Card, Using], Awaitable[str | None]] | None = None,
) -> Route:
    async def carry(card: Card, reach: Reach, using: Using) -> Card:
        looked_first = await checked_sends.before_trying(card, using)
        if looked_first != checked_sends.SEND_IT:
            return looked_first
        unknown = carrying(card.kind).unknown
        try:
            try:
                done = await call(card, reach)
            finally:
                checked_sends.after_trying(card, using)
        except ProviderError as error:
            if may_have_done(error):
                # The service failed on its own side after taking it: it may have gone.
                logger.warning("executing a %s card ended unknown: %s", card.kind, error)
                return finish(card, using, "unknown", problem=unknown)
            checked_sends.refused(card, using)
            if error.kind == "rate_limited":
                problem = f"{taking_the_send(card, reach.named)} {STILL_RATE_LIMITING}"
                return finish(card, using, "failed", problem=problem)
            return finish(card, using, "failed", problem=str(error))
        except crm_changes.Unconfirmed as unconfirmed:
            return finish(card, using, "unknown", problem=str(unconfirmed))
        except httpx.HTTPError as error:
            logger.warning("executing a %s card ended unknown: %s", card.kind, type(error).__name__)
            return finish(card, using, "unknown", problem=unknown)
        logger.info("executed a %s card", card.kind)
        return finish(
            card,
            using,
            "sent",
            result_id=done.result_id,
            result_link=done.link,
            problem=done.problem,
        )

    return _through_connection(carry, first=first)


async def _replied_since(card: Card, using: Using) -> str | None:
    bound = campaign_cards.mailbox_recipient(using.database, card.id)
    if bound is None:
        return None
    try:
        if await campaign_threads.replied(using.database, using, *bound):
            return "This person replied or was suppressed since the last check; nothing was sent."
    except campaign_threads.Unchecked as error:
        return str(error) + " Nothing was sent, so it can't reach someone who already replied."
    except AuthorityChanged as error:
        return str(error)
    return None


async def _send_email(card: Card, reach: Reach) -> _Done:
    message_id = await mail.send(reach, await outgoing(card, reach))
    return _Done(message_id, await result_links.of_email(reach, message_id))


async def _change_calendar(card: Card, reach: Reach) -> _Done:
    payload = card.payload
    notify = payload.get("notify", True) or any(
        guest.lower() != reach.account.lower() for guest in payload["attendees"]
    )
    event_id = await change_calendar(reach, payload, notify=bool(notify), stamp=card.id)
    return _Done(event_id, await result_links.of_event(reach, payload, event_id))


async def _run_request(card: Card, reach: Reach) -> _Done:
    return _Done(await _request(reach, card.payload))


async def _send_slack(card: Card, reach: Reach) -> _Done:
    sent = await slack_sends.send(reach, card.payload)
    return _Done(sent.ts, sent.link)


async def _change_crm(card: Card, reach: Reach) -> _Done:
    record_id, note_problem = await crm_changes.make(
        card, reach, reach.using.database, now=reach.now()
    )
    link = result_links.of_crm_record(reach, card.payload, record_id)
    return _Done(record_id, link, problem=note_problem or None)


async def outgoing(card: Card, reach: Reach) -> Outgoing:
    payload = card.payload
    files = await file_sources.fetch_all(
        payload.get("attachments", []),
        reach.using,
        reach,
        most_bytes=MAX_ATTACHED,
        too_big="The attachments are too big for one email (over"
        f" {MAX_ATTACHED // file_sources.MB} MB), so nothing was sent. Put them in your Drive and"
        " send the link instead.",
        nothing="Nothing was sent.",
    )
    raw_forwarding = payload.get("forwarding")
    forwarding = cast(JsonObject, raw_forwarding) if isinstance(raw_forwarding, dict) else None
    fwd_plain = str(forwarding.get("plain") or "") if forwarding is not None else ""
    fwd_html = str(forwarding.get("html") or "") if forwarding is not None else ""
    return Outgoing(
        sender_name=str(payload.get("from_name") or reach.connection.name),
        sender=str(payload.get("from_address") or reach.account),
        to=payload["to"],
        cc=payload.get("cc", []),
        bcc=payload.get("bcc", []),
        subject=payload["subject"],
        body=payload["body"],
        thread_id=payload.get("thread_id"),
        in_reply_to=payload.get("in_reply_to"),
        references=payload.get("references"),
        attachments=[(file.name, file.mime_type, file.content) for file in files],
        signature="" if payload.get("signature_removed") else (payload.get("signature") or ""),
        footer=payload.get("footer") or "",
        stamp=card.id,
        forwarded_plain=fwd_plain,
        forwarded_html=fwd_html,
    )


async def _request(reach: Reach, payload: JsonObject) -> str:
    provider = reach.connection.provider
    method = provider_catalogues.methods(provider)[payload["method"]]
    if method.refused is not None:
        raise ProviderError("failed", method.refused)
    answer = await reach.call(
        lambda token: api_call.call(
            reach.provider.http,
            token,
            reach.provider.app,
            method,
            payload["url"],
            payload["query"],
            payload["body"],
        )
    )
    made = ("id", "documentId", "spreadsheetId", "presentationId", "name")
    return next((str(answer[field]) for field in made if answer.get(field)), "")


@dataclass(frozen=True)
class _DeviceAsk:
    method: str
    params: Callable[[JsonObject], JsonObject]
    nothing_done: str
    done_id: Callable[[JsonObject], str]


def _on_device(ask: _DeviceAsk) -> Route:
    async def route(card: Card, using: Using, devices: Devices) -> Card:
        mac_app = facts(card.kind).mac_app
        assert mac_app is not None
        unknown = carrying(card.kind).unknown
        params, within_s = ask.params(card.payload), _DEVICE_WITHIN_S
        try:
            if using.before_request:
                using.before_request()
            if card_files.carried(card.kind, card.payload):
                params["files"] = await text_files.staged(card, using, devices)
                within_s += text_files.sending_within_s(len(params["files"]))
            answered = await devices.ask(
                mac_app,
                ask.method,
                params,
                within_s=within_s,
                device_id=card.connection_id,
                stopped=using.stopped,
            )
        except AuthorityChanged as error:
            return finish(card, using, "failed", problem=str(error))
        except text_files.NotStaged as error:
            return finish(card, using, "failed", problem=str(error))
        except Refused as refused:
            return finish(card, using, "failed", problem=f"{refused.message} {ask.nothing_done}")
        except NotAnswered as error:
            if error.asked:
                return finish(card, using, "unknown", problem=unknown)
            return finish(card, using, "failed", problem=f"{error} {ask.nothing_done}")
        if answered.result.get("confirmed") is False:
            logger.warning("a %s card's files weren't confirmed on the user's Mac", card.kind)
            return finish(card, using, "unknown", problem=unknown)
        logger.info("executed a %s card on the user's Mac", card.kind)
        return finish(card, using, "sent", result_id=ask.done_id(answered.result))

    return route


_ADD_TO_NOTE = _DeviceAsk(
    "notes.append",
    lambda payload: {"id": payload["note_id"], "text": payload["text"], "private_only": False},
    "Nothing was added.",
    lambda answer: str(answer["note"]["id"]),
)
_SEND_TEXT = _DeviceAsk(
    "imessage.send",
    lambda payload: {
        "chat_id": payload.get("chat_id"),
        "to": payload.get("to"),
        "text": payload["text"],
    },
    "Nothing was sent.",
    lambda answer: str(answer["sent_to"]),
)


async def _on_site(card: Card, using: Using, _devices: Devices) -> Card:
    return await site_sends.send_on_site(card, using)


async def _let_the_page_go(card: Card, using: Using) -> None:
    if using.cloud_computer is None:
        return
    held_by = site_sends.browser_of(using.database, card)
    await using.cloud_computer.parked.release(
        str(card.payload["parked_id"]), task_id=held_by.id if held_by else None
    )


def _saved(save: Callable[[Card, Using], Card]) -> Route:
    async def route(card: Card, using: Using, _devices: Devices) -> Card:
        return save(card, using)

    return route


def _is_link(card: Card) -> bool:
    return purchases.provider(card.payload) == purchases.LINK


async def _cancel_at_link(card: Card, using: Using) -> None:
    if _is_link(card):
        await link_purchases.cancel(card, using)


def _email_edits(card: Card, payload: JsonObject, edits: Mapping[str, Any]) -> JsonObject:
    """A reply's subject can't change: Gmail files a reply under another subject as a new thread."""
    before = card.payload
    if not payload.get("to"):
        raise CardRefused("An email needs at least one recipient.")
    for field in ("to", "cc", "bcc"):
        for written in cast(list[object], payload.get(field) or []):
            if not one_address(str(written)):
                raise CardRefused(f"{written} isn't an email address.")
    if "from_address" in edits:
        payload = _email_from_edit(card, before, payload, str(edits["from_address"] or ""))
    if "remove_signature" in edits:
        payload.pop("remove_signature", None)
        payload["signature_removed"] = bool(edits["remove_signature"])
    subject = str(payload.get("subject") or "").strip()
    if before.get("thread_id"):
        if "subject" in edits and subject != str(before.get("subject") or "").strip():
            raise CardRefused("A reply keeps its thread's subject, so it stays in the thread.")
    elif not subject:
        raise CardRefused("A new email needs a subject.")
    return payload


def _email_from_edit(
    card: Card, before: JsonObject, payload: JsonObject, requested: str
) -> JsonObject:
    wanted = requested.strip().lower()
    options: list[JsonObject] = [
        cast(JsonObject, opt)
        for opt in cast(list[object], before.get("from_options") or [])
        if isinstance(opt, dict)
    ]
    matched = next(
        (
            opt
            for opt in options
            if str(opt.get("address") or "").strip().lower() == wanted
            and opt.get("connection_id") == card.connection_id
        ),
        None,
    ) or next(
        (opt for opt in options if str(opt.get("address") or "").strip().lower() == wanted),
        None,
    )
    if matched is None:
        raise CardRefused(f"Atlas can't send this email from {requested or 'that address'}.")
    target_conn = str(matched.get("connection_id") or "")
    if (before.get("thread_id") or before.get("forwarding")) and target_conn != card.connection_id:
        raise CardRefused("A reply or forward must be sent from the same account.")
    updated = {
        **payload,
        "from_address": str(matched["address"]),
        "from_name": str(matched.get("display_name") or ""),
        "from_connection_id": target_conn,
        "from_account": str(matched.get("account") or matched["address"]),
    }
    if "signature" in matched:
        updated["signature"] = str(matched["signature"] or "")
    elif target_conn != card.connection_id:
        updated["signature"] = ""
    return updated


def _calendar_edits(_card: Card, payload: JsonObject, edits: Mapping[str, Any]) -> JsonObject:
    if not edits:
        return payload
    if payload.get("action") in ("cancel", "respond"):
        raise CardRefused("A cancel or an answer to an invite can't be edited; ask Atlas instead.")
    if payload.get("notes_cut") and "description" in edits:
        raise CardRefused(
            "Outlook lets Atlas read only part of these notes, so it can't change them."
        )
    times: dict[str, datetime] = {}
    for name in ("start", "end"):
        if payload.get(name) is None:
            continue
        try:
            moment = datetime.fromisoformat(str(payload[name]))
        except ValueError:
            raise CardRefused(f"The {name} isn't a time Atlas can read.") from None
        if moment.utcoffset() is None:
            raise CardRefused(f"The {name} needs its time zone.")
        times[name] = moment
    if "start" in times and "end" in times and times["end"] <= times["start"]:
        raise CardRefused("The meeting has to end after it starts.")
    payload["changed"] = sorted({*payload.get("changed", []), *edits})
    return payload


def _slack_edits(card: Card, payload: JsonObject, edits: Mapping[str, Any]) -> JsonObject:
    if "text" not in edits:
        return payload
    if not str(edits["text"]).strip():
        raise CardRefused("A Slack message needs some words.")
    return slack_sends.edited(card.payload, str(edits["text"]))


def _spend_edits(card: Card, _payload: JsonObject, edits: Mapping[str, Any]) -> JsonObject:
    try:
        return cost_cards.approved(card.payload, dict(edits))
    except ValueError as refused:
        raise CardRefused(str(refused)) from None


def _crm_edits(card: Card, _payload: JsonObject, edits: Mapping[str, Any]) -> JsonObject:
    try:
        return crm_proposals.edited(card.payload, edits)
    except crm_proposals.Refused as refused:
        raise CardRefused(str(refused)) from refused


def _field_edits(card: Card, payload: JsonObject, edits: Mapping[str, Any]) -> JsonObject:
    if "fields" not in edits:
        return payload
    fields: list[JsonObject] = card.payload["fields"]
    labels = [str(field["label"]) for field in fields]
    for label in edits["fields"]:
        if label not in labels:
            raise CardRefused(f"This card has no field {label}.")
    words: Mapping[str, str] = edits["fields"]
    payload["fields"] = [
        {**field, "value": words.get(field["label"], field["value"])} for field in fields
    ]
    for field in payload["fields"]:
        if field.get("one_line") and "\n" in str(field["value"]):
            raise CardRefused(f"{field['label']} holds one line: take out the line break.")
    return payload


def _gone(what: str) -> Callable[[Card], str]:
    def said(card: Card) -> str:
        return f"{card.payload[what]} was disconnected, so nothing was sent."

    return said


class CarriedByItsRun(AssertionError):
    """A card its run carries out reached `approvals.execute`, which nothing calls with one."""


async def _carried_by_its_run(card: Card, _using: Using, _devices: Devices) -> Card:
    raise CarriedByItsRun(f"A {card.kind} card is carried out by the run that made it, not here.")


_BY_ITS_RUN = Carrying(route=_carried_by_its_run)
_EMAIL = Carrying(
    route=_by_provider(_send_email, first=_replied_since),
    unknown=UNKNOWN,
    checked_edits=_email_edits,
)
_CALENDAR = Carrying(route=_by_provider(_change_calendar), checked_edits=_calendar_edits)
_REQUEST = Carrying(route=_by_provider(_run_request))
_SLACK = Carrying(
    route=_by_provider(_send_slack),
    unknown=UNKNOWN_SLACK,
    disconnected=lambda card: (
        f"{card.payload['workspace']} workspace disconnected, so nothing was sent."
    ),
    checked_edits=_slack_edits,
)
_CRM = Carrying(
    route=_by_provider(_change_crm),
    disconnected=lambda card: f"{card.payload['crm']} was disconnected, so nothing was changed.",
    checked_edits=_crm_edits,
)
_NOTE = Carrying(route=_on_device(_ADD_TO_NOTE), unknown=UNKNOWN_NOTE)
_TEXT = Carrying(route=_on_device(_SEND_TEXT), unknown=UNKNOWN_TEXT)
_SPEND = Carrying(
    route=_by_its_module(cost_cards.execute),
    unknown=cost_cards.UNKNOWN_SPEND,
    disconnected=lambda card: f"{card.payload['app']} was disconnected, so no credits were spent.",
    checked_edits=_spend_edits,
)
_CAMPAIGN = Carrying(
    route=_by_its_module(launch_cards.execute),
    unknown=launch_cards.UNKNOWN_SEND,
    disconnected=_gone("workspace"),
)
_WEBSITE = Carrying(
    route=_on_site,
    unknown=site_sends.UNKNOWN_ON_SITE,
    release=_let_the_page_go,
    let_go=lambda _card: (
        "The page Atlas filled was let go when you dismissed it: ask Atlas to fill it in again."
    ),
    checked_edits=_field_edits,
)
_LAUNCH = Carrying(
    route=_by_its_module(app_launches.run),
    unknown=app_launches.UNKNOWN_LAUNCH,
    disconnected=_gone("app"),
)
_MONEY_APP = Carrying(
    route=_by_its_module(finance_cards.execute),
    unknown=finance_cards.UNKNOWN_FINANCE,
    disconnected=lambda card: f"{card.payload['app']} was disconnected, so nothing was changed.",
)


async def _carry_purchase(card: Card, using: Using, devices: Devices) -> Card:
    if purchases.is_vault(card.payload):
        done = await vault_purchases.execute(card, using, using.database)
        logger.info("executed a %s card: %s", card.kind, done.status)
        return finish(card, using, done.status, problem=done.problem, outcome=done.outcome)
    return await _by_its_module(ramp_purchases.execute)(card, using, devices)


# Ramp and Vault purchases execute synchronously here: Link's own Allow is a Link purchase's yes.
_PURCHASE = Carrying(
    route=_carry_purchase,
    unknown=purchases.UNKNOWN_PURCHASE,
    disconnected=lambda card: f"{card.payload['app']} was disconnected, so nothing was bought.",
    release=_cancel_at_link,
    let_go=lambda card: (
        "Link cancelled this purchase when you dismissed it: ask Atlas again."
        if _is_link(card)
        else None
    ),
)


def _record(kind: CardKind) -> Carrying:
    match kind:
        case "email.send":
            return _EMAIL
        case "calendar.change":
            return _CALENDAR
        case "google.request" | "microsoft.request":
            return _REQUEST
        case "slack.send":
            return _SLACK
        case "crm.change":
            return _CRM
        case "notes.append":
            return _NOTE
        case "imessage.send":
            return _TEXT
        case "credits.spend":
            return _SPEND
        case "instantly.send":
            return _CAMPAIGN
        case "browser.send":
            return _WEBSITE
        case "app.launch":
            return _LAUNCH
        case "finance.write":
            return _MONEY_APP
        case "finance.buy":
            return _PURCHASE
        case "rule.change":
            return Carrying(route=_saved(rule_changes.save))
        case "skill.save":
            return Carrying(route=_saved(skill_suggestions.save))
        case "lessons.offer":
            return Carrying(route=_saved(lesson_offers.carry))
        case "tool.action" | "auto_review.action" | "mac_app.use":
            return _BY_ITS_RUN
        case "screen_control.lease":
            return Carrying(route=screen_lease_start.start)
        case _:
            assert_never(kind)


_CARRYING: dict[CardKind, Carrying] = {kind: _record(kind) for kind in KINDS}


def carrying(kind: CardKind) -> Carrying:
    return _CARRYING[kind]


def edited(card: Card, edits: Mapping[str, Any]) -> JsonObject:
    """The card's payload with the user's `edits`. Raises CardRefused, in the user's words, for an
    edit the card can't take."""
    refused = set(edits) - facts(card.kind).editable
    if refused:
        raise CardRefused(f"These can't be changed on this card: {', '.join(sorted(refused))}.")
    payload = {**card.payload, **{field: edits[field] for field in edits if field != "files"}}
    payload = carrying(card.kind).checked_edits(card, payload, edits)
    if "files" in edits:
        try:
            payload = card_files.kept(card.kind, card.payload, payload, edits["files"])
        except card_files.Refused as refused:
            raise CardRefused(str(refused)) from refused
    if facts(card.kind).mac_app and not str(payload.get("text", "")).strip():
        if not card_files.carried(card.kind, card.payload):
            raise CardRefused("Say what to write.")
        if not card_files.carried(card.kind, payload):
            raise CardRefused("Keep a file or write some words: there's nothing else to send.")
        payload["text"] = ""
    return payload
