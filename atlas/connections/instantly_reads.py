"""Reading Instantly's campaigns and replies through a connection: the workspace's campaigns with
their numbers (one analytics read for them all), one campaign's sequence, sending accounts and
schedule, and the replies leads sent, newest first, as plain text. Reads only. Every campaign
read asks for those an AI Sales Agent manages too, and every replies read for both of the
Unibox's tabs: Instantly leaves either out unless asked."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, cast

from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_objects
from atlas.integrations.mail_text import html_to_text

type Json = dict[str, Any]

# Instantly's numbers for a campaign's status.
DRAFT, ACTIVE, PAUSED, COMPLETED = 0, 1, 2, 3
# Instantly's campaign statuses, in the rep's words.
STATUSES: dict[int, str] = {
    DRAFT: "draft",
    ACTIVE: "active",
    PAUSED: "paused",
    COMPLETED: "completed",
    4: "running subsequences",
    -1: "accounts unhealthy",
    -2: "bounce protection",
    -99: "account suspended",
}
# The statuses of a campaign that sends nothing.
NOT_SENDING = frozenset({DRAFT, PAUSED})
# The statuses the rep can ask for by name, by their words.
NAMED_STATUSES = {STATUSES[status]: status for status in (DRAFT, ACTIVE, PAUSED, COMPLETED)}
# The most Instantly gives a page.
PER_PAGE = 100
# Pages of campaigns read to name the campaigns replies came to.
_NAMED_PAGES = 10
# Every campaign read asks for these: Instantly leaves out an AI Sales Agent's otherwise.
_EVERY_CAMPAIGN = {"include_ai_sales_agent_campaigns": "true"}
_DAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")


@dataclass(frozen=True)
class Numbers:
    leads: int = 0
    # People the sequence has started for.
    contacted: int = 0
    sent: int = 0
    # People who opened at least one email.
    opened: int = 0
    # People who replied (each once).
    replied: int = 0
    bounced: int = 0
    unsubscribed: int = 0


@dataclass(frozen=True)
class CampaignSummary:
    id: str
    name: str
    # In words (`status_words`), and Instantly's number for it (None when it didn't say).
    status: str
    status_code: int | None
    numbers: Numbers


@dataclass(frozen=True)
class Variant:
    subject: str
    # Its words as plain text, and the HTML Instantly sends.
    text: str
    html: str


@dataclass(frozen=True)
class Step:
    # Days Instantly waits after this email before the next one.
    wait_days: float
    variants: tuple[Variant, ...]


@dataclass(frozen=True)
class Campaign:
    summary: CampaignSummary
    steps: tuple[Step, ...]
    # The sending accounts' addresses, and who every email is copied to.
    accounts: tuple[str, ...]
    cc: tuple[str, ...]
    bcc: tuple[str, ...]
    # When it sends, as "Mon-Fri 09:00-17:00 Europe/Berlin", one line a schedule.
    schedule: tuple[str, ...]
    start_date: str | None
    end_date: str | None
    daily_limit: int | None
    stop_on_reply: bool
    created: datetime | None


@dataclass(frozen=True)
class Reply:
    id: str
    # The lead's address, and the address they wrote from.
    lead: str
    sender: str
    # The sending account it came back to.
    to: str
    subject: str
    text: str
    at: datetime | None
    campaign_id: str | None
    thread_id: str | None
    unread: bool
    auto_reply: bool
    actual_sender: str = ""


@dataclass(frozen=True)
class Replies:
    replies: list[Reply]
    # Where the next page starts; None on the last.
    cursor: str | None


async def campaigns(
    reach: Reach, *, status: int | None = None, words: str | None = None, most: int
) -> tuple[list[CampaignSummary], bool]:
    """Up to `most` of the workspace's campaigns in Instantly's order, each with its numbers,
    and whether there are more. Raises ProviderError, httpx errors."""
    found: list[Json] = []
    cursor: str | None = None
    seen: set[str] = set()
    more = False
    while len(found) < most:
        params: Json = {"limit": min(PER_PAGE, most - len(found))} | _EVERY_CAMPAIGN
        params |= {"status": status} if status is not None else {}
        params |= {"search": words} if words else {}
        params |= {"starting_after": cursor} if cursor else {}
        page = await reach.instantly().request(reach, "GET", "/campaigns", params=params)
        listed = _items(page)
        found += listed
        following: object = page.get("next_starting_after")
        more = bool(following)
        if not more:
            break
        if not listed or not isinstance(following, str) or following in seen:
            raise ProviderError("failed", "Instantly's campaign list never ended; try again.")
        seen.add(following)
        cursor = following
    numbers = await _numbers(reach, None)
    return [_summary(campaign, numbers) for campaign in found], more


async def named_like(reach: Reach, words: str) -> list[tuple[str, str]]:
    """The id and name of each campaign Instantly finds by `words` in its name, the first
    page's worth. Raises ProviderError, httpx errors."""
    params = {"search": words, "limit": PER_PAGE} | _EVERY_CAMPAIGN
    page = await reach.instantly().request(reach, "GET", "/campaigns", params=params)
    return [(str(c.get("id")), str(c.get("name") or "")) for c in _items(page)]


async def names(reach: Reach) -> dict[str, str]:
    """Every campaign's name by its id, up to `_NAMED_PAGES` pages. Raises ProviderError, httpx
    errors."""
    named: dict[str, str] = {}
    cursor: str | None = None
    for _ in range(_NAMED_PAGES):
        params: Json = {"limit": PER_PAGE} | _EVERY_CAMPAIGN
        params |= {"starting_after": cursor} if cursor else {}
        page = await reach.instantly().request(reach, "GET", "/campaigns", params=params)
        named |= {str(c.get("id")): str(c.get("name") or "") for c in _items(page)}
        cursor = page.get("next_starting_after") or None
        if cursor is None:
            break
    return named


async def campaign(reach: Reach, campaign_id: str) -> Campaign:
    """One campaign, with its numbers. Raises ProviderError (`not_found` for an id the
    workspace doesn't have), httpx errors."""
    found = await reach.instantly().request(reach, "GET", f"/campaigns/{campaign_id}")
    numbers = await _numbers(reach, campaign_id)
    # Instantly uses only the first sequence.
    sequences = json_objects(found.get("sequences"))
    sequence = sequences[0] if sequences else {}
    steps = tuple(
        Step(
            float(step.get("delay") or 0), tuple(map(_variant, json_objects(step.get("variants"))))
        )
        for step in json_objects(sequence.get("steps"))
    )
    schedule = cast(Json, found.get("campaign_schedule") or {})
    return Campaign(
        summary=_summary(found, numbers),
        steps=steps,
        accounts=_strings(found.get("email_list")),
        cc=_strings(found.get("cc_list")),
        bcc=_strings(found.get("bcc_list")),
        schedule=tuple(map(_when, json_objects(schedule.get("schedules")))),
        start_date=schedule.get("start_date"),
        end_date=schedule.get("end_date"),
        daily_limit=found.get("daily_limit"),
        stop_on_reply=bool(found.get("stop_on_reply")),
        created=_time(found.get("timestamp_created")),
    )


async def replies(
    reach: Reach,
    *,
    campaign_id: str | None,
    lead: str | None,
    unread: bool,
    after: datetime | None,
    before: datetime | None,
    most: int,
    cursor: str | None,
) -> Replies:
    """A page of up to `most` replies leads sent, newest first. Raises ProviderError, httpx
    errors."""
    # `mode`: the Unibox's primary tab and its Others tab both.
    params: Json = {"email_type": "received", "mode": "emode_all", "limit": min(most, PER_PAGE)}
    given: Json = {
        "campaign_id": campaign_id,
        "lead": lead,
        "is_unread": "true" if unread else None,
        "min_timestamp_created": _utc(after),
        "max_timestamp_created": _utc(before),
        "starting_after": cursor,
    }
    params |= {name: value for name, value in given.items() if value is not None}
    page = await reach.instantly().request(reach, "GET", "/emails", params=params)
    return Replies([_reply(email) for email in _items(page)], page.get("next_starting_after"))


async def sent_messages(reach: Reach, *, campaign_id: str, cursor: str | None) -> Replies:
    """A bounded authenticated page of actual sent emails, retaining source IDs and timestamps."""
    params: Json = {
        "email_type": "sent",
        "mode": "emode_all",
        "limit": PER_PAGE,
        "campaign_id": campaign_id,
    }
    if cursor:
        params["starting_after"] = cursor
    page = await reach.instantly().request(reach, "GET", "/emails", params=params)
    return Replies([_reply(email) for email in _items(page)], page.get("next_starting_after"))


async def _numbers(reach: Reach, campaign_id: str | None) -> dict[str, Numbers]:
    params = {"id": campaign_id} if campaign_id else None
    answer = await reach.instantly().request(reach, "GET", "/campaigns/analytics", params=params)
    return {str(entry.get("campaign_id")): _counted(entry) for entry in _items(answer)}


def _counted(entry: Json) -> Numbers:
    def number(name: str) -> int:
        value = entry.get(name)
        return value if isinstance(value, int) else 0

    replied = "reply_count_unique" if "reply_count_unique" in entry else "reply_count"
    return Numbers(
        leads=number("leads_count"),
        contacted=number("contacted_count"),
        sent=number("emails_sent_count"),
        opened=number("open_count"),
        replied=number(replied),
        bounced=number("bounced_count"),
        unsubscribed=number("unsubscribed_count"),
    )


def status_code(status: object) -> int | None:
    """Instantly's number for a campaign's status as it gave it; None when it gave none."""
    return status if isinstance(status, int) and not isinstance(status, bool) else None


def status_words(status: int | None) -> str:
    """A campaign's status in the rep's words ("draft", "active"; "unknown" for None)."""
    if status is None:
        return "unknown"
    return STATUSES.get(status, f"status {status}")


def _summary(campaign: Json, numbers: dict[str, Numbers]) -> CampaignSummary:
    campaign_id, status = str(campaign.get("id")), status_code(campaign.get("status"))
    return CampaignSummary(
        id=campaign_id,
        name=str(campaign.get("name") or ""),
        status=status_words(status),
        status_code=status,
        numbers=numbers.get(campaign_id, Numbers()),
    )


def _variant(variant: Json) -> Variant:
    html = str(variant.get("body") or "")
    return Variant(str(variant.get("subject") or ""), html_to_text(html), html)


def _strings(value: object) -> tuple[str, ...]:
    given = cast(list[object], value) if isinstance(value, list) else []
    return tuple(str(item) for item in given)


def _when(schedule: Json) -> str:
    days = cast(Json, schedule.get("days") or {})
    on = [_DAYS[int(day)] for day in sorted(days, key=int) if days[day] and day.isdigit()]
    timing = cast(Json, schedule.get("timing") or {})
    hours = f"{timing.get('from', '?')}-{timing.get('to', '?')}"
    return " ".join(part for part in (",".join(on), hours, schedule.get("timezone")) if part)


def _reply(email: Json) -> Reply:
    body = cast(Json, email.get("body") or {})
    words = body.get("text") or html_to_text(str(body.get("html") or ""))
    return Reply(
        id=str(email.get("id")),
        lead=str(email.get("lead") or ""),
        sender=str(email.get("from_address_email") or email.get("lead") or ""),
        actual_sender=str(email.get("from_address_email") or ""),
        to=str(email.get("eaccount") or ""),
        subject=str(email.get("subject") or ""),
        text=str(words or email.get("content_preview") or "").strip(),
        at=_time(email.get("timestamp_email") or email.get("timestamp_created")),
        campaign_id=email.get("campaign_id"),
        thread_id=email.get("thread_id"),
        unread=bool(email.get("is_unread")),
        auto_reply=bool(email.get("is_auto_reply")),
    )


def _items(answer: Json) -> list[Json]:
    return json_objects(answer.get("items"))


def _time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _utc(moment: datetime | None) -> str | None:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z") if moment else None
