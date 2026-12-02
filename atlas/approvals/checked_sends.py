"""Checked sends (GLOSSARY.md): an approved send Atlas can tell went or not by looking at the
provider, so it looks before asking the user. An email or new meeting carries its card stamp
(the card's id: the email's Message-ID and X-Ref header, or Outlook's extended property; the
meeting's Google event id, or Outlook's transactionId and extended property); a Slack message is
the user's own in its conversation saying its words; a calendar update, cancel or answer is read
back and compared with what the card asked and with the meeting as it stood before the card's
first try. A send that ended unknown is looked for and settles itself as sent, or as not sent
once it could no longer land and an email's provider could no longer be slow to show it
(`mail.sent_lags_by`); and a Try again sends only once that has passed for the last try (only
the landing, when the provider refused it outright) and a look since found nothing, so it never
sends twice and never overwrites a calendar change someone else made since
(docs/adr/2026-10-26-a-card-stamps-what-it-sends-and-atlas-looks-before-asking.md). While Atlas
checks, the card says so (`checked_tries.checking`) and the user isn't asked; they are asked only
when the provider can't say, or the meeting was changed some other way."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx

from atlas.approvals import result_links
from atlas.connections import calendar, mail, slack_sends
from atlas.connections.reach import NotConnected, Reach, Using, reach_bound
from atlas.integrations.errors import ProviderError
from atlas.store import action_reviews, checked_tries, step_reconciliation, tasks
from atlas.store import approvals as cards
from atlas.store.approvals import Card, JsonObject, find_card
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

# How long after a try ended (Atlas stopped waiting for its answer) its send may still land: a
# provider that took it as Atlas's wait ran out (30 s a request, `integrations.providers`) has
# finished it by then. Not found past it, and past the while an email's provider may take to show
# a send it took (`mail.sent_lags_by`: Gmail's search, Outlook's Outbox), it never went.
LANDS_WITHIN = timedelta(minutes=2)
# How far before a try the provider's record of it is read from, as its clock and the engine's
# may differ.
_CLOCKS_DIFFER_BY = timedelta(minutes=1)
# How often a wait on the engine's clock looks at it again, in seconds.
_GLANCE = 1.0

EMAIL_FOUND = "Atlas found it in your Sent folder."
EMAIL_NOT_THERE = "Atlas looked in your Sent folder and it isn't there, so it didn't go."
SLACK_FOUND = "Atlas found the message in Slack."
SLACK_NOT_THERE = "Atlas looked in Slack and the message isn't there, so it didn't go."
EVENT_FOUND = "Atlas found the meeting on your calendar."
EVENT_NOT_THERE = "Atlas looked on your calendar and the meeting isn't there, so it wasn't made."
CHANGE_FOUND = "Atlas found the change on the meeting."
CHANGE_NOT_THERE = "Atlas looked at the meeting and the change isn't there, so it wasn't made."
# Gone however it went: Atlas can't tell who took it off.
OFF_CALENDAR = "The meeting is off your calendar."
OFF_NOT_THERE = (
    "Atlas looked on your calendar and the meeting is still on it, so it wasn't cancelled."
)
DECLINE_FOUND = "Atlas found the meeting declined on your calendar."
DECLINE_NOT_THERE = "Atlas looked on your calendar and the meeting isn't declined, so it wasn't."
ANSWER_FOUND = "Atlas found your answer on the meeting."
ANSWER_NOT_THERE = "Atlas looked at the meeting and your answer isn't on it, so it wasn't sent."
COULD_NOT_CHECK = (
    "Atlas couldn't check whether the last try went, so it sent nothing this time. Try again in a"
    " moment."
)
CHANGED_SINCE = (
    "Someone changed the meeting since Atlas's last try, so Atlas changed nothing this time: look"
    " at it, then ask Atlas again."
)

# What a look saw of the card's send: `there`; `not_there`; `changed_since`, a meeting changed
# neither as the card asked nor left as it stood, so Atlas can't tell and won't make it again.
type Seen = Literal["there", "not_there", "changed_since"]


@dataclass(frozen=True)
class _Looked:
    """What looking for a card's send saw (None when the provider couldn't say), and what Atlas
    says it saw."""

    seen: Seen | None
    said: str = ""
    result_id: str | None = None
    result_link: str | None = None


@dataclass(frozen=True)
class _Words:
    """What Atlas says when a look finds the send, and when it doesn't."""

    found: str
    not_there: str


_EMAIL = _Words(EMAIL_FOUND, EMAIL_NOT_THERE)
_SLACK = _Words(SLACK_FOUND, SLACK_NOT_THERE)
_NEW_MEETING = _Words(EVENT_FOUND, EVENT_NOT_THERE)


def checked(card: Card) -> bool:
    """Whether the card's send is a checked send: an email, a meeting change of any kind, and a
    Slack message with words (`slack_sends.checked`)."""
    match card.kind:
        case "email.send" | "calendar.change":
            return True
        case "slack.send":
            return slack_sends.checked(card.payload)
        case _:
            return False


async def before_trying(card: Card, using: Using) -> Card | None:
    """Record that a try of the card's checked send begins, keeping the meeting a calendar
    change touches as it stands before the first try. A card tried before (a Try again) is
    looked for first, once its last try could no longer land (waiting until then on the engine's
    clock): found, it ends sent and nothing goes again; when the provider can't say, or the
    meeting changed some other way, it ends failed with nothing sent. None: send it, and call
    `after_trying` once the send is over."""
    if not checked(card):
        return None
    latest = checked_tries.find(using.database, card.id)
    if latest is not None:
        await _wait_until(using, _landed_by(card, latest, using))
        looked = await _look(card, using)
        match looked.seen:
            case "not_there":
                ended = None
            case "there":
                ended = cards.finish(
                    using.database,
                    card.id,
                    "sent",
                    result_id=looked.result_id,
                    result_link=looked.result_link,
                    outcome={"said": "Atlas checked: " + looked.said},
                )
            case "changed_since":
                ended = cards.finish(using.database, card.id, "failed", problem=CHANGED_SINCE)
            case None:
                ended = cards.finish(using.database, card.id, "failed", problem=COULD_NOT_CHECK)
        if looked.seen != "not_there":
            # Never None, which would send it again.
            return ended or find_card(using.database, card.id) or card
    before = await _as_it_stands(card, using) if latest is None else None
    checked_tries.tried(using.database, card.id, now=using.clock().timestamp(), before=before)
    return None


def refused(card: Card, using: Using) -> None:
    """Record that the provider refused the try `before_trying` let go outright, so it took
    nothing: a Try again then waits only LANDS_WITHIN after it, not an email provider's lag."""
    if checked(card):
        checked_tries.refused(using.database, card.id)


def after_trying(card: Card, using: Using) -> None:
    """Record that the try `before_trying` let go has ended, however it ended: its send may still
    land up to LANDS_WITHIN from now."""
    if checked(card):
        checked_tries.ended(using.database, card.id, now=using.clock().timestamp())


def lookable(card: Card, using: Using) -> bool:
    """Whether the card is a checked send that ended unknown after a try, so Atlas can look."""
    return (
        card.status == "unknown"
        and checked(card)
        and checked_tries.find(using.database, card.id) is not None
    )


async def settle_by_looking(card: Card, using: Using) -> Card:
    """Look for the unknown card's send: found, it is sent; not there, it is looked for again
    once it could no longer land (waiting on the engine's clock), and still not there it didn't
    go. When the provider can't say, or the meeting changed some other way, it stays unknown and
    the user is asked (`checked_tries`). The card as it stands after. Never raises for the
    provider's sake."""
    # Its try has ended by now at the latest: the engine may have stopped during it.
    checked_tries.ended(using.database, card.id, now=using.clock().timestamp())
    looked = await _look(card, using)
    if looked.seen == "not_there" and (latest := checked_tries.find(using.database, card.id)):
        await _wait_until(using, _landed_by(card, latest, using))
        looked = await _look(card, using)
    if looked.seen in (None, "changed_since"):
        checked_tries.ask_user(using.database, card.id)
    else:
        _settle(card, using, looked)
    return find_card(using.database, card.id) or card


async def found_at_once(card: Card, using: Using) -> Card:
    """A checked send Atlas carried out at once, with no card the user approved first, that ended
    unknown: looked for once straight away, so one that went is sent and the step that sent it
    reads done. Otherwise it stays unknown for `settle_by_looking`, which waits until it could no
    longer land. The card as it stands after. Never raises for the provider's sake."""
    if not lookable(card, using):
        return card
    checked_tries.ended(using.database, card.id, now=using.clock().timestamp())
    looked = await _look(card, using)
    if looked.seen == "there":
        _settle(card, using, looked)
    return find_card(using.database, card.id) or card


def give_up(card: Card, using: Using) -> Card:
    """Atlas can no longer tell whether the card's send went (its look broke): the user is asked.
    The card as it stands."""
    checked_tries.ask_user(using.database, card.id)
    return find_card(using.database, card.id) or card


def _landed_by(card: Card, latest: checked_tries.LatestTry, using: Using) -> datetime:
    """When the last try's send could no longer land and still be missing from a look: LANDS_WITHIN
    and the provider's lag after it ended, or after now when its end was never recorded; no lag
    after a try the provider refused outright, as it took nothing."""
    ended = latest.ended_at if latest.ended_at is not None else using.clock().timestamp()
    lag = timedelta(0) if latest.refused else _lags_by(card, using)
    return datetime.fromtimestamp(ended, UTC) + LANDS_WITHIN + lag


def _lags_by(card: Card, using: Using) -> timedelta:
    """How long after its provider took the card's send a look may still miss it: an email's
    provider's own while (`mail.sent_lags_by`); none for a Slack message or a meeting, read
    directly."""
    reach = reach_bound(using, card.connection_id) if card.connection_id else None
    if card.kind != "email.send" or reach is None or reach.clients.mail is None:
        return timedelta(0)
    return mail.sent_lags_by(reach)


async def _wait_until(using: Using, moment: datetime) -> None:
    while (left := (moment - using.clock()).total_seconds()) > 0:  # noqa: ASYNC110 - polled on the engine's clock, so a test that moves it ends the wait too
        await asyncio.sleep(min(left, _GLANCE))  # noqa: TID251 - glances at the engine's clock between waits


async def _as_it_stands(card: Card, using: Using) -> calendar.Snapshot | None:
    """The meeting a calendar update, cancel or answer changes, as it stands before its first
    try; None for any other send, and when the calendar can't say (then only the change as asked
    reads as done)."""
    if card.kind != "calendar.change" or card.payload["action"] == "create":
        return None
    reach = reach_bound(using, card.connection_id) if card.connection_id else None
    if reach is None:
        return None
    try:
        return await calendar.as_it_stands(reach, card.payload)
    except (ProviderError, NotConnected, httpx.HTTPError) as error:
        logger.info("couldn't read a meeting before changing it: %s", type(error).__name__)
        return None


async def _look(card: Card, using: Using) -> _Looked:
    reach = reach_bound(using, card.connection_id) if card.connection_id else None
    if reach is None:
        return _Looked(None)
    try:
        return await _looked(card, using, reach)
    except (ProviderError, NotConnected, httpx.HTTPError) as error:
        logger.info("couldn't look for a %s card's send: %s", card.kind, type(error).__name__)
        return _Looked(None)


async def _looked(card: Card, using: Using, reach: Reach) -> _Looked:
    """What the provider shows of the card's send. Raises when it can't say."""
    payload = card.payload
    if card.kind == "email.send":
        since, until = _around_the_try(card, using)
        found = await mail.find_sent(reach, card.id, since=since, until=until)
        if found is None:
            return _Looked("not_there", _EMAIL.not_there)
        return _Looked("there", _EMAIL.found, found, await result_links.of_email(reach, found))
    if card.kind == "slack.send":
        since, until = _around_the_try(card, using)
        posted = await slack_sends.find_posted(
            reach,
            payload,
            after=datetime.fromtimestamp(since, UTC),
            before=datetime.fromtimestamp(until, UTC),
        )
        if posted is None:
            return _Looked("not_there", _SLACK.not_there)
        return _Looked("there", _SLACK.found, posted.ts, posted.link)
    if payload["action"] == "create":
        made = await calendar.find_created(reach, str(payload["calendar_id"]), card.id)
        if made is None:
            return _Looked("not_there", _NEW_MEETING.not_there)
        link = await result_links.of_event(reach, payload, made)
        return _Looked("there", _NEW_MEETING.found, made, link)
    return await _read_back(card, using, reach)


async def _read_back(card: Card, using: Using, reach: Reach) -> _Looked:
    """What the meeting a calendar update, cancel or answer changes reads as now. Raises when the
    calendar can't say."""
    payload, event_id = card.payload, str(card.payload["event_id"])
    latest = checked_tries.find(using.database, card.id)
    words = _change_words(payload)
    match await calendar.read_back(reach, payload, latest.before if latest else None):
        case "applied":
            link = await result_links.of_event(reach, payload, event_id)
            return _Looked("there", words.found, event_id, link)
        case "off_calendar":
            return _Looked("there", OFF_CALENDAR, event_id)
        case "not_applied":
            return _Looked("not_there", words.not_there)
        case "changed_since":
            return _Looked("changed_since", CHANGED_SINCE)


def _change_words(payload: JsonObject) -> _Words:
    """What Atlas says it saw of a calendar update, cancel or answer."""
    match payload["action"]:
        case "cancel" if payload.get("declines"):
            return _Words(DECLINE_FOUND, DECLINE_NOT_THERE)
        case "cancel":
            return _Words(OFF_CALENDAR, OFF_NOT_THERE)
        case "respond":
            return _Words(ANSWER_FOUND, ANSWER_NOT_THERE)
        case _:
            return _Words(CHANGE_FOUND, CHANGE_NOT_THERE)


def _around_the_try(card: Card, using: Using) -> tuple[float, float]:
    """When the provider dated the send, if it took it at all, in Unix seconds: from its try's
    start until LANDS_WITHIN after the try ended, give or take the two clocks' difference.
    Looking no further keeps what is read through small however much the user has sent since."""
    latest = checked_tries.find(using.database, card.id)
    now = using.clock().timestamp()
    tried = latest.tried_at if latest else 0.0
    ended = latest.ended_at if latest and latest.ended_at is not None else now
    skew = _CLOCKS_DIFFER_BY.total_seconds()
    until = min(now, ended + LANDS_WITHIN.total_seconds())
    return tried - skew, until + skew


def _settle(card: Card, using: Using, looked: _Looked) -> None:
    """Record what Atlas saw, all at once or not at all: on the step the card's task waits on the
    user's word about, which then carries on, and on the card."""
    database, now = using.database, using.clock().timestamp()
    found = looked.seen == "there"
    task = action_reviews.task_for(database, card.id)
    with transaction(database):
        resolved = task is not None and step_reconciliation.resolve_step(
            database,
            task.id,
            card.tool_call_id,
            "completed" if found else "failed",
            looked.said,
            now=now,
            by="atlas",
        )
        cards.settle_unknown(
            database,
            card.id,
            "sent" if found else "failed",
            said=looked.said,
            result_id=looked.result_id,
            result_link=looked.result_link,
        )
        if resolved and task is not None:
            tasks.continue_task(database, task.id, now=now)
