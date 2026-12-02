"""CRM edits, from chat, a routine or Atlas's own work, use each provider's validation and
read-back through the action executor, with no card
(docs/adr/2026-10-15-atlas-edits-crm-records-without-a-card.md). Legacy callers outside a task
retain approval-card proposals; teammates' records, unsupported fields and unknown stages are
refused before any write. The record changed is the one a Rolodex page links: a person page's
`crm`, or a deal's on its company's page."""

import json
from typing import Literal, cast

import httpx

from atlas.approvals import approvals
from atlas.connections import crm_changes
from atlas.connections.crm_changes import Refused
from atlas.connections.reach import Reach, named_by
from atlas.integrations.errors import ProviderError
from atlas.store import rolodex_pages
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_people import CrmLink, accounts_of, crm_links_of, deal_by_key
from atlas.store.rolodex_rules import folded
from atlas.store.rolodex_top_block import kind_of_path
from atlas.tools.arguments import text
from atlas.tools.call_targets import Found, Target
from atlas.tools.connected import acting, listed, reachable_from
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import Account, Effects, JsonObject, ToolContext, register, tool_error

type _Subject = Literal["person", "deal"]

_NO_CRM = (
    "No CRM is connected. Ask the user to connect HubSpot, Salesforce or Pipedrive on the"
    " Connectors page."
)
_RECORD = (
    "a person's page (people/<slug>.md), email address or name, or a deal's key"
    " (companies/<slug>.md#<deal name>)"
)


async def crm_change(args: JsonObject, context: ToolContext) -> str:
    named, note = text(args, "record"), text(args, "note")
    asked = args.get("changes")
    asked = cast(JsonObject, asked) if isinstance(asked, dict) else {}
    if named is None:
        return tool_error(f"record is required: {_RECORD}.")
    if not asked and note is None:
        return tool_error("Give changes, a note to add, or both.")
    crm = "The CRM"
    try:
        found = await RECORD.of(args, context)
        if found is None:
            raise Refused(_NO_CRM)
        reach, (subject, subject_id, name, link) = found.reach, found.data
        crm = crm_changes.crm_name(reach)
        record = await crm_changes.record_now(reach, link.word, link.record_id)
        payload = crm_changes.proposal(
            record, crm=crm, subject_id=subject_id, asked=asked, note=note
        )
        if payload["subject"] != subject:
            raise Refused(f"{name}'s CRM link is a {record.word}, not a {subject}'s record.")
    except (Refused, ProviderError) as refused:
        return tool_error(str(refused))
    except httpx.HTTPError:
        return tool_error(f"{crm} didn't answer. Try again in a moment.")
    card = approvals.propose(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        reach=reach,
        kind="crm.change",
        payload=payload,
        summary=crm_changes.summary(payload),
        now=context.clock().timestamp(),
    )
    message = (
        f"Proposed: the change to {payload['name']} in {crm} is waiting for the user's approval in"
        f" the chat. Nothing has changed in {crm} yet."
    )
    return proposes(
        ProposedCard(card.id),
        json.dumps({"message": message, "approval_id": card.id}, ensure_ascii=False),
    )


def linked_record(
    args: JsonObject, context: ToolContext
) -> tuple[_Subject, str, str, CrmLink, Reach]:
    """The Rolodex subject and its selected CRM link and account, which a change's target finds
    once (`RECORD`). Raises Refused before provider access when the record or account is
    ambiguous."""
    named = text(args, "record")
    if named is None:
        raise Refused(f"record is required: {_RECORD}.")
    subject, subject_id, name = _the_record(named)
    link, reach = _linked(context, subject_id, name, text(args, "crm"))
    return subject, subject_id, name, link, reach


async def _found_record(
    args: JsonObject, context: ToolContext
) -> Found[tuple[_Subject, str, str, CrmLink]] | None:
    """The CRM account the record's link is in, with the record (`linked_record`)."""
    subject, subject_id, name, link, reach = linked_record(args, context)
    return Found([reach], (subject, subject_id, name, link))


# The record a change is to and the CRM account it is in, found once: its level applies there,
# and the change's card is made there.
RECORD = Target(_found_record, lambda error: str(error) if isinstance(error, Refused) else None)


def _the_record(named: str) -> tuple[_Subject, str, str]:
    """The deal (by its key) or person (by page, address or name) the words name on the Rolodex's
    pages: its kind, its key or page path, and its name. Raises Refused."""
    path, hash_, deal_name = named.strip().partition("#")
    path = path if path.endswith(".md") else path + ".md"
    if hash_:
        deal = deal_by_key(f"{path}#{deal_name}")
        if deal is None:
            raise Refused(
                f"No deal in the Rolodex is {named!r}: read the company's page with ReadRolodexFile"
                " for its deals' names."
            )
        return "deal", deal.key, deal.name
    if kind_of_path(path) == "company":
        raise Refused(
            f"{named} is a company: Atlas changes a person or a deal in the CRM. Name the deal"
            " as companies/<slug>.md#<deal name>."
        )
    page = rolodex_pages.indexed(path) if kind_of_path(path) == "person" else None
    if page is None and (holder := rolodex_pages.page_for_handle(named)) is not None:
        page = rolodex_pages.indexed(holder)
    if page is None:
        called = [p for p in rolodex_pages.listed("person") if folded(named) in _names(p)]
        if len(called) > 1:
            raise Refused(
                f"{len(called)} people in the Rolodex are called {named}:"
                f" {', '.join(p.path for p in called)}. Choose one by their page."
            )
        page = called[0] if called else None
    if page is None:
        raise Refused(
            f"No one in the Rolodex is {named!r}. Find them with SearchRolodex; record is"
            f" {_RECORD}."
        )
    return "person", page.path, page.name


def _names(page: IndexedPage) -> set[str]:
    others = cast("list[object]", page.top.get("other_names") or [])
    return {folded(str(name)) for name in [page.name, *others]}


def _linked(
    context: ToolContext, subject_id: str, name: str, crm: str | None
) -> tuple[CrmLink, Reach]:
    """The record's CRM link on its page and the connection to the CRM account it is in (the one
    `crm` names, `_called`, when it is in several). Raises Refused, listing the accounts when
    `crm` names none of them."""
    crms = [r for r in acting(context, reachable_from(context, None)) if crm_changes.changeable(r)]
    if not crms:
        raise Refused(_NO_CRM)
    if crm is not None:
        named = [r for r in crms if _called(r, crm)]
        if not named:
            raise Refused(
                f"No connected CRM account is {crm}. Connected: "
                + "; ".join(listed(r) for r in crms)
                + ". Leave crm out: the record's page names its account."
            )
        crms = named
    linked = [
        (link, reach)
        for link in crm_links_of(subject_id)
        for reach in crms
        if link.account in accounts_of(reach.connection)
    ]
    if not linked:
        where = crm or ", ".join(dict.fromkeys(crm_changes.crm_name(r) for r in crms))
        raise Refused(
            f"{name} isn't linked to a record in {where}, so there's nothing there to change."
            " Atlas changes only records it has read from the user's CRM."
            + (" Leave crm out: the record's page names its account." if crm else "")
        )
    if len({r.connection.id for _, r in linked}) > 1:
        each = "; ".join(
            dict.fromkeys(f"{r.connection.described} (crm: {r.connection.id})" for _, r in linked)
        )
        raise Refused(f"{name} is in several CRM accounts: {each}. Choose its crm identifier.")
    return linked[0]


def _called(reach: Reach, crm: str) -> bool:
    """Whether `crm` names this CRM account in any form the model reads it in: as the run's
    connections list it (its address), as a refusal lists it (`listed`), by its connection id, the
    CRM's name ("HubSpot"), the CRM account's name, or as a page's CRM link names it
    (`hubspot:4412`)."""
    account = reach.connection.crm
    return named_by(
        reach,
        crm,
        reach.connection.id,
        listed(reach),
        reach.connection.described,
        crm_changes.crm_name(reach),
        account.name if account else "",
        *accounts_of(reach.connection),
    )


_CHANGES: JsonObject = {
    "type": "object",
    "properties": {
        "stage": {
            "type": "string",
            "description": "A deal's stage, as its pipeline in the CRM names it.",
        },
        "amount": {"type": "string", "description": "A deal's amount, a number such as 25000."},
        "close_date": {
            "type": "string",
            "description": "A deal's close date, year first: 2026-11-30.",
        },
        "next_step": {"type": "string", "description": "A deal's next step, in words."},
        "title": {"type": "string", "description": "A person's job title."},
        "phone": {"type": "string", "description": "A person's phone number."},
        "company": {"type": "string", "description": "A person's company, as written."},
    },
}

register(
    "EditCrmRecord",
    {
        "description": (
            "Change a deal or person in the user's CRM (HubSpot, Salesforce or Pipedrive): a"
            " deal's stage, amount, close date or next step, a person's title, phone or"
            " company, or a note added to either. Keeping the CRM current is your job: an edit"
            " the user asked for, or one their routine or your own work finds is due, runs at"
            " once with provider read-back. If the user asked to review"
            " first, show the CRM action card and wait for the user's yes on it. Only the"
            " user's own records: a teammate's is refused. Find the person or the deal's"
            " company with SearchRolodex and read the page with ReadRolodexFile first: the record"
            " changed is the one the page's CRM link names (a person's crm, a deal's own)."
            " Claim a change only after its recorded outcome confirms it. Returns that"
            " outcome, or the card the change waits on. Not for a new record, another field or"
            " another CRM: find that action with SearchAppActions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "record": {
                    "type": "string",
                    "description": f"The record to change: {_RECORD}.",
                },
                "crm": {
                    "type": "string",
                    "description": "Usually left out: the record's CRM link on its page names"
                    " its account. Give it when the record is in several accounts, by the"
                    " connection id the refusal lists, or when the user named one: its"
                    " address, the CRM's name or the account's name.",
                },
                "changes": {**_CHANGES, "description": "Each field to change, with its new value."},
                "note": {
                    "type": "string",
                    "description": "A note to add to the record in the CRM, in the user's words.",
                },
            },
            "required": ["record"],
        },
    },
    crm_change,
    needs=Account("crm"),
    namespace="apps",
    step=("update", "a record in your CRM"),
    effects=Effects(
        scope_checked=True,
        makes_card=True,
        requested_action="Execute a requested reversible CRM change in the selected record and"
        " account.",
        auto_review="when its card runs",
        acts=True,
    ),
    row=("Update records", "changes"),
    target=RECORD,
)
