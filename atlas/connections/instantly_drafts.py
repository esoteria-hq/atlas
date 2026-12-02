"""Making a campaign in Instantly and putting people in it, through a connection: the workspace's
sending accounts, a campaign's status, a new campaign in Instantly's shape (Instantly makes
every new campaign a draft, which sends nothing until it is activated), and leads added 1,000 a
call, each call skipping anyone already anywhere in the workspace."""

import html
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from atlas.connections.instantly_reads import status_code, status_words
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_objects
from atlas.store.prospects import Prospect

type Json = dict[str, Any]

# The most leads Instantly takes in one call.
PER_CALL = 1_000
# The most sending accounts read, a page of 100 at a time.
_ACCOUNT_PAGES = 10
# Instantly's sending accounts' statuses, in the rep's words.
_ACCOUNT_STATUSES = {
    1: "active",
    2: "paused",
    3: "paused for maintenance",
    -1: "connection error",
    -2: "soft bounce error",
    -3: "sending error",
}
# Instantly's counts of the leads it didn't add, by its name for each reason.
NOT_ADDED = (
    "skipped_count",
    "duplicated_leads",
    "duplicate_email_count",
    "invalid_email_count",
    "in_blocklist",
)
# Why Instantly didn't add a lead, by its count's name (`NOT_ADDED`), in the rep's words.
WHY_NOT_ADDED = {
    "skipped_count": "already in a campaign or list in the workspace",
    "duplicated_leads": "already in this campaign",
    "duplicate_email_count": "on the list twice with the same email",
    "invalid_email_count": "with an email Instantly says isn't valid",
    "in_blocklist": "on the workspace's block list",
}
# Instantly's numbers for the days of the week, Sunday first.
DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")


@dataclass(frozen=True)
class SendingAccount:
    email: str
    # Its status in words ("active", "paused", "connection error").
    status: str


@dataclass(frozen=True)
class Email:
    """One email of a sequence: its subject (empty on a follow-up sent in the same thread), its
    words as plain text, and the days Instantly waits after it before the next."""

    subject: str
    text: str
    then_wait_days: int


@dataclass(frozen=True)
class Schedule:
    # Days of the week by their first three letters ("mon").
    days: tuple[str, ...]
    start: str
    end: str
    # One of Instantly's zones (`integrations.instantly_zones.ZONES`).
    zone: str


@dataclass(frozen=True)
class Draft:
    name: str
    emails: Sequence[Email]
    accounts: Sequence[str]
    schedule: Schedule
    daily_limit: int
    stop_on_reply: bool


@dataclass(frozen=True)
class Made:
    id: str
    # Its status in words, as Instantly gave it ("draft").
    status: str


@dataclass
class Added:
    """What adding leads did so far: how many Instantly added, its count of those it didn't by
    its reason (`NOT_ADDED`), and the places, in the leads given, of the ones it didn't."""

    added: int = 0
    not_added: dict[str, int] = field(default_factory=dict[str, int])
    left: list[int] = field(default_factory=list[int])


class AddingStopped(Exception):
    """Adding leads stopped part way: `added` says what was done before, `cause` why (a
    ProviderError, or an httpx error when Instantly didn't answer)."""

    def __init__(self, added: Added, cause: Exception) -> None:
        super().__init__(str(cause))
        self.added = added
        self.cause = cause


async def sending_accounts(reach: Reach) -> list[SendingAccount]:
    """The workspace's sending accounts, in Instantly's order. Raises ProviderError, httpx
    errors."""
    found: list[SendingAccount] = []
    cursor: str | None = None
    for _ in range(_ACCOUNT_PAGES):
        params: Json = {"limit": 100} | ({"starting_after": cursor} if cursor else {})
        page = await reach.instantly().request(reach, "GET", "/accounts", params=params)
        for account in json_objects(page.get("items")):
            if account.get("email"):
                words = _account_status(account.get("status"))
                found.append(SendingAccount(str(account["email"]), words))
        cursor = page.get("next_starting_after") or None
        if cursor is None:
            break
    return found


async def make_campaign(reach: Reach, draft: Draft) -> Made:
    """A new campaign made from `draft`; Instantly makes it a draft, sending nothing. Raises
    ProviderError, httpx errors."""
    made = await reach.instantly().request(reach, "POST", "/campaigns", body=_campaign(draft))
    return Made(str(made.get("id") or ""), status_words(status_code(made.get("status"))))


async def campaign_status(reach: Reach, campaign_id: str) -> tuple[str, int | None]:
    """The campaign's name and Instantly's number for its status (0 draft, 1 active, 2
    paused, ...; None when Instantly didn't say). Raises ProviderError (`not_found`), httpx
    errors."""
    found = await reach.instantly().request(reach, "GET", f"/campaigns/{campaign_id}")
    return str(found.get("name") or campaign_id), status_code(found.get("status"))


async def add_leads(reach: Reach, campaign_id: str, leads: Sequence[Json]) -> Added:
    """Add `leads` to the campaign, `PER_CALL` a call, skipping anyone already anywhere in the
    workspace. Raises AddingStopped with what was done when a call fails."""
    added = Added()
    for start in range(0, len(leads), PER_CALL):
        some = leads[start : start + PER_CALL]
        body: Json = {"campaign_id": campaign_id, "leads": list(some), "skip_if_in_workspace": True}
        try:
            answer = await reach.instantly().request(reach, "POST", "/leads/add", body=body)
        except (ProviderError, httpx.HTTPError) as error:
            raise AddingStopped(added, error) from error
        count_added(added, answer, start, len(some))
    return added


def lead(prospect: Prospect) -> Json:
    """A prospect row as Instantly's lead: its email, names, company and web address, and job
    title, leaving out what the row doesn't know: a last name an app hid part of ("We***r") is
    not known, so `{{lastName}}` stays empty rather than showing it."""
    first, _, last = prospect.name.strip().partition(" ")
    fields = {
        "email": prospect.email.strip(),
        "first_name": first,
        "last_name": "" if "*" in last else last.strip(),
        "company_name": prospect.company,
        "website": prospect.website,
        "job_title": prospect.title,
    }
    return {name: value for name, value in fields.items() if value}


def prospect_of(lead: Json) -> Prospect:
    """An Instantly lead as a prospect, enough to tell whether the rep left them out."""

    def field(name: str) -> str:
        value = lead.get(name)
        return value.strip() if isinstance(value, str) else ""

    name = f"{field('first_name')} {field('last_name')}".strip()
    return Prospect(
        name=name, company=field("company_name"), website=field("website"), email=field("email")
    )


def count_added(added: Added, answer: Json, start: int, sent: int) -> None:
    """Count what one `/leads/add` answer says into `added`: `sent` leads given from `start`."""
    added.added += _number(answer, "leads_uploaded")
    for reason in NOT_ADDED:
        if _number(answer, reason):
            added.not_added[reason] = added.not_added.get(reason, 0) + _number(answer, reason)
    created = {item.get("index") for item in json_objects(answer.get("created_leads"))}
    added.left += [start + n for n in range(sent) if n not in created]


def _campaign(draft: Draft) -> Json:
    schedule = draft.schedule
    last = len(draft.emails) - 1
    steps = [
        {
            "type": "email",
            "delay": 0 if n == last else email.then_wait_days,
            "delay_unit": "days",
            "variants": [{"subject": email.subject, "body": as_html(email.text)}],
        }
        for n, email in enumerate(draft.emails)
    ]
    return {
        "name": draft.name,
        "campaign_schedule": {
            "schedules": [
                {
                    "name": "Atlas",
                    "timing": {"from": schedule.start, "to": schedule.end},
                    "days": {str(n): day in schedule.days for n, day in enumerate(DAYS)},
                    "timezone": schedule.zone,
                }
            ]
        },
        "sequences": [{"steps": steps}],
        "email_list": list(draft.accounts),
        "daily_limit": draft.daily_limit,
        "stop_on_reply": draft.stop_on_reply,
    }


def as_html(text: str) -> str:
    """Plain words as an email body Instantly sends: escaped, each line break a `<br/>`."""
    lines = text.replace("\r\n", "\n").strip().split("\n")
    return "<br/>".join(html.escape(line.rstrip(), quote=False) for line in lines)


def _account_status(status: object) -> str:
    """A sending account's status Instantly gave, in the rep's words."""
    known = _ACCOUNT_STATUSES.get(status) if isinstance(status, int) else None
    return known or f"status {status}"


def _number(answer: Json, name: str) -> int:
    value = answer.get(name)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0
