"""How each app with events describes its items for an Atlas card's about line (`app_items`): the
title, state, people and link it reads from what the app sent. A description returns None when the
app sent too little to say; the item then falls back to its app, title and link."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import quote

from atlas import item_links

if TYPE_CHECKING:
    from atlas.store.observations import Observation

type Json = dict[str, Any]


@dataclass(frozen=True)
class AppItem:
    # The app as the rep knows it: "Linear".
    app: str
    # "ENG-412 · API key for staging"
    title: str
    # Where it stands in its app: "In Progress"; None when the app says nothing of it.
    state: str | None
    # The people on it, by name, else address.
    people: tuple[str, ...]
    # Opens the item in its app or the browser; None when the app gave no way to.
    link: str | None
    # Its short reference in its app ("ENG-412", "atlas#12", "1042"); None when it has none.
    ref: str | None = None


type Description = Callable[[str, "Observation", str | None], AppItem | None]

_TITLE_KEYS = ("title", "name", "subject", "summary", "display_name", "label", "description")
_LINK_KEYS = ("url", "html_url", "link", "htmlLink", "webLink", "web_url", "permalink")
_MOST_PEOPLE = 6


def first_text(found: object, keys: tuple[str, ...]) -> str | None:
    """The first non-empty text under any of `keys` in `found`, searching nested records."""
    if isinstance(found, dict):
        record = cast(Json, found)
        for key in keys:
            value = record.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        for value in record.values():
            if isinstance(value, dict) and (text := first_text(cast(object, value), keys)):
                return text
    return None


def fallback(app: str, observation: Observation) -> AppItem | None:
    """Any app's item as its app, title and link, from the record it sent."""
    record = _current(observation.context)
    title = first_text(record, _TITLE_KEYS)
    if title is None:
        return None
    link = first_text(record, _LINK_KEYS)
    return AppItem(app, _line(title), None, (), link if _web(link) else None)


def _current(context: Json) -> Json:
    for key, value in context.items():
        if key.startswith("current_") and isinstance(value, dict):
            return cast(Json, value)
    return {}


def _line(text: str) -> str:
    return " ".join(text.split())[:200]


def _web(link: str | None) -> bool:
    return bool(link and link.startswith("https://"))


def _people(*names: object) -> tuple[str, ...]:
    found: list[str] = []
    for name in names:
        if isinstance(name, dict):
            person = cast(Json, name)
            name = person.get("name") or person.get("displayName") or person.get("address")
            name = name or person.get("email") or person.get("login") or person.get("handle")
        if isinstance(name, str) and name.strip() and name.strip() not in found:
            found.append(name.strip())
    return tuple(found[:_MOST_PEOPLE])


def _item(
    app: str,
    title: object,
    state: object = None,
    people: tuple[str, ...] = (),
    link: object = None,
    ref: object = None,
) -> AppItem | None:
    if not isinstance(title, str) or not title.strip():
        return None
    words = state.replace("_", " ").strip() if isinstance(state, str) and state.strip() else None
    url = link if isinstance(link, str) and _web(link) else None
    short = str(ref).strip() if isinstance(ref, (str, int)) and str(ref).strip() else None
    return AppItem(
        app, _line(title), words[:1].upper() + words[1:] if words else None, people, url, short
    )


def _mail(app: str, observation: Observation, address: str | None) -> AppItem | None:
    message = cast(Json, observation.context.get("message") or {})
    thread = cast(Json, observation.context.get("current_thread") or {})
    subject = message.get("subject") or thread.get("subject")
    thread_id = message.get("thread_id") or thread.get("thread_id")
    if app == "Gmail":
        link = item_links.gmail(address, str(thread_id)) if thread_id else None
    else:
        mail_id = message.get("provider_id") or observation.resource.rsplit("/", 1)[-1]
        link = f"https://outlook.office.com/mail/deeplink/read/{quote(str(mail_id), safe='')}"
    people = _people(message.get("sender"))
    # An email has no number of its own: the about line names it by its subject, else its sender
    # (live 2026-11-25 an invoice's card read only "Gmail").
    ref = _line(subject) if isinstance(subject, str) and subject.strip() else None
    return _item(
        app, subject or "(no subject)", None, people, link, ref or next(iter(people), None)
    )


def _outlook(app: str, observation: Observation, address: str | None) -> AppItem | None:
    if observation.source != "graph.mail":
        return _mail(app, observation, address)
    mail_id = observation.resource.rsplit("/", 1)[-1]
    link = f"https://outlook.office.com/mail/deeplink/read/{quote(mail_id, safe='')}"
    return _item(app, "An email in Outlook", None, (), link)


def _google_calendar(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    event = cast(Json, observation.context.get("current_resource") or {})
    guests = [g for g in cast(list[Json], event.get("attendees") or []) if not g.get("self")]
    state = "Starts soon" if observation.context.get("approaching_meeting") else None
    if event.get("status") == "cancelled" or observation.context.get("source_absent"):
        state = "Cancelled"
    title = event.get("summary") or ("A cancelled meeting" if state == "Cancelled" else None)
    return _item(app, title, state, _people(*guests), event.get("htmlLink"))


def _outlook_calendar(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    event_id = observation.resource.rsplit("/", 1)[-1]
    link = f"https://outlook.office.com/calendar/item/{quote(event_id, safe='')}"
    return _item(app, "A meeting in Outlook Calendar", None, (), link)


def _slack(app: str, observation: Observation, address: str | None) -> AppItem | None:
    talk = cast(Json, observation.context.get("current_conversation") or {})
    messages = cast(list[Json], talk.get("messages") or [])
    link = next((m.get("link") for m in messages if m.get("link")), None)
    channel, _, thread = observation.resource.partition(":")
    if link is None and address and channel and thread:
        link = f"https://{address}/archives/{channel}/p{thread.replace('.', '')}"
    title = talk.get("label") or "A Slack thread"
    return _item(app, title, None, _people(*(m.get("author") for m in messages)), link)


def _linear(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    issue = cast(Json, cast(Json, observation.context.get("current_issue") or {}).get("issue"))
    if not issue:
        return None
    title = " · ".join(str(part) for part in (issue.get("identifier"), issue.get("title")) if part)
    state = cast(Json, issue.get("state") or {}).get("name")
    return _item(
        app, title, state, _people(issue.get("assignee")), issue.get("url"), issue.get("identifier")
    )


def _github(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    issue = cast(Json, observation.context.get("current_issue") or {})
    pull = cast(Json, observation.context.get("current_pull_request") or {})
    repository = cast(Json, observation.context.get("repository") or {})
    number = issue.get("number") or observation.resource.rsplit(":", 1)[-1]
    name = repository.get("full_name")
    title = f"{name}#{number} · {issue.get('title')}" if name else issue.get("title")
    state = "Merged" if pull.get("merged") else issue.get("state")
    people = _people(issue.get("user"), *cast(list[Json], issue.get("assignees") or []))
    # Its repository by name alone beside its number: "atlas-agent#12".
    ref = f"{str(name).rsplit('/', 1)[-1]}#{number}" if name and number else None
    return _item(app, title, state, people, issue.get("html_url"), ref)


def _notion(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    page = cast(Json, observation.context.get("current_page") or {})
    lines = [ln.lstrip("# ").strip() for ln in str(page.get("markdown") or "").splitlines()]
    page_id = observation.resource.rsplit(":", 1)[-1].replace("-", "")
    title = next((line for line in lines if line), "A Notion page")
    return _item(app, title, None, (), f"https://www.notion.so/{page_id}")


def _figma(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    file = cast(Json, observation.context.get("current_file") or {})
    found: object = observation.context.get("current_comments") or []
    if isinstance(found, dict):
        found = cast(Json, found).get("comments") or []
    comments = cast(list[object], found) if isinstance(found, list) else []
    people = _people(*(cast(Json, c).get("user") for c in comments if isinstance(c, dict)))
    return _item(app, file.get("name"), None, people, file.get("url"))


def _crm(app: str, observation: Observation, address: str | None) -> AppItem | None:
    record = cast(Json, observation.context.get("current_record") or {})
    kind, _, record_id = observation.resource.removeprefix("crm:").partition(":")
    title = record.get("name") or record.get("subject") or record.get("kind")
    state = record.get("stage_label") or record.get("stage")
    people = _people(record.get("company"), record.get("sender"))
    provider = cast(str, observation.context.get("provider") or app.lower())
    return _item(
        app, title, state, people, item_links.crm_record(provider, address, kind, record_id)
    )


def _finance(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    """Stripe, QuickBooks and Xero records: an invoice, or Stripe's charge, refund or payment."""
    record = cast(Json, observation.context.get("current_record") or {})
    kind, _, record_id = observation.resource.removeprefix("finance:").partition(":")
    customer = record.get("customer_name") or cast(Json, record.get("CustomerRef") or {}).get(
        "name"
    )
    customer = customer or cast(Json, record.get("Contact") or {}).get("Name")
    number = record.get("number") or record.get("DocNumber") or record.get("InvoiceNumber")
    noun = kind.replace("_", " ").capitalize()
    title = f"{noun} {number}" if number else noun
    title = f"{title} · {customer}" if customer else title
    state = record.get("status") or record.get("Status")
    links = {
        "Stripe": f"https://dashboard.stripe.com/{_stripe_path(kind)}/{record_id}",
        "QuickBooks": f"https://app.qbo.intuit.com/app/invoice?txnId={record_id}",
        "Xero": f"https://go.xero.com/AccountsReceivable/View.aspx?InvoiceID={record_id}",
    }
    return _item(app, title, state, _people(customer), links.get(app), number)


def _stripe_path(kind: str) -> str:
    return {"invoice": "invoices", "refund": "refunds"}.get(kind, "payments")


def _declared(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    """A record a declared watch reads (a money app's transaction or expense, a CRM's lead,
    person, deal or opportunity), in whatever words its app answers with."""
    record = _record(observation.context.get("current_record"))
    who = record.get("counterpartyName") or record.get("merchant_name") or record.get("merchant")
    first, last = record.get("first_name"), record.get("last_name")
    person = " ".join(str(p) for p in (first, last) if p) or None
    title = first_text(record, ("display_name", "fullName", "title", "name", "memo")) or person
    title = title or (str(who) if isinstance(who, str) else None)
    if title is None:
        return None
    state = record.get("status_label") or record.get("status") or record.get("state")
    link = first_text(record, ("html_url", "url", "link"))
    return _item(app, title, state if isinstance(state, str) else None, _people(who), link)


def _record(found: object) -> Json:
    record = cast(Json, found) if isinstance(found, dict) else {}
    for key in ("data", "deal", "transaction", "expense", "account", "lead", "person"):
        inner = record.get(key)
        if isinstance(inner, dict):
            return cast(Json, inner)
    leads = record.get("leads")
    return cast(Json, leads[0]) if isinstance(leads, list) and leads else record


def _imessage(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    resource = cast(Json, observation.context.get("current_resource") or {})
    talk = cast(Json, resource.get("conversation") or {})
    people = _people(*cast(list[object], talk.get("people") or []))
    return _item(app, talk.get("name") or ", ".join(people) or None, None, people)


def _notes(app: str, observation: Observation, _address: str | None) -> AppItem | None:
    note = cast(Json, cast(Json, observation.context.get("current_resource") or {}).get("note"))
    if not note:
        return None
    return _item(app, note.get("title"), note.get("folder"))


DESCRIPTIONS: dict[str, Description] = {
    "gmail": _mail,
    "outlook": _outlook,
    "google_calendar": _google_calendar,
    "outlook_calendar": _outlook_calendar,
    "slack": _slack,
    "linear": _linear,
    "github": _github,
    "notion": _notion,
    "figma": _figma,
    **{crm: _crm for crm in ("hubspot", "salesforce", "pipedrive")},
    **{money: _finance for money in ("stripe", "quickbooks", "xero")},
    **{
        declared: _declared
        for declared in (
            "ramp",
            "brex",
            "mercury",
            "close",
            "copper",
            "folk",
            "affinity",
            "activecampaign",
            "nutshell",
        )
    },
    "imessage": _imessage,
    "apple_notes": _notes,
}
