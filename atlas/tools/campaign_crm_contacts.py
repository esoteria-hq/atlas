"""Ensure observed contacts in the selected CRM under current scope and durable ownership; each
contact's Rolodex page keeps its CRM link (a page with only their name, address and link is made
for someone the Rolodex has no page for)."""

import asyncio
import json
from collections.abc import Callable
from dataclasses import asdict

import httpx

from atlas.authority import AuthorityChanged, guarded
from atlas.campaign_types import Campaign
from atlas.connections import crm_changes, crm_contacts
from atlas.connections.reach import Reach
from atlas.integrations.crm_types import CrmPerson
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.store import campaign_crm, campaign_operations, tasks
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.rolodex_pages import Refused, edit_day
from atlas.store.rolodex_people import crm_account, crm_person, rep_addresses
from atlas.tools.campaign_execution import displayed
from atlas.tools.registry import JsonObject, ToolContext


def _make_guard(campaign: Campaign, task: tasks.Task, context: ToolContext) -> Callable[[], None]:
    def guard() -> None:
        if context.decision.authority_guard:
            context.decision.authority_guard()
        try:
            campaign_operations.current(
                context.database,
                campaign,
                task,
                context.run_state.instruction_revision,
                context.clock().timestamp(),
                historical=True,
            )
        except ValueError as error:
            raise AuthorityChanged(str(error)) from error

    return guard


async def ensure(
    campaign: Campaign,
    fields: dict[str, str],
    reach: Reach,
    context: ToolContext,
    *,
    retry_failed: bool = False,
) -> JsonObject:
    assert context.run_state.task is not None
    receipt = campaign_crm.claim_contact(
        context.database,
        campaign,
        context.run_state.task,
        context.run_state.instruction_revision,
        fields,
        reach.connection.id,
        now=context.clock().timestamp(),
        retry_failed=retry_failed,
    )
    if receipt["reused"]:
        return await _reuse(receipt, fields, reach, context)
    task = context.run_state.task
    guard = _make_guard(campaign, task, context)

    result: JsonObject
    creation_started = False
    created_contact = False
    try:
        with guarded(guard):
            guard()
            record = await crm_contacts.search(reach, fields["email"])
            created = record is None
            if created:
                await _authorize(campaign, fields, reach, context)
                guard()
                creation_started = True
                record = await crm_contacts.create(reach, fields)
                created_contact = True
            assert record is not None
            if not isinstance(record.record, CrmPerson) or fields["email"].casefold() not in {
                value.casefold() for value in record.record.emails
            }:
                raise ValueError("CRM contact read-back does not match the observed email.")
            result = {
                "word": record.word,
                "crm_id": record.record.id,
                "created": created,
                "contact": asdict(record.record),
            }
            page = _link(record.record, record.word, fields["email"], reach, context)
    except (ProviderError, httpx.HTTPError, ValueError, AuthorityChanged) as error:
        result = {
            "error": str(error),
            "phase": "creation" if creation_started else "lookup",
            "uncertain": creation_started
            and (
                created_contact
                or isinstance(error, (httpx.HTTPError, AuthorityChanged))
                or isinstance(error, ProviderError)
                and may_have_done(error)
            ),
        }
        page = None
    except asyncio.CancelledError:
        campaign_operations.finish(
            context.database,
            receipt["operation_id"],
            {
                "error": "Stopped during CRM contact work",
                "uncertain": creation_started,
                "phase": "creation" if creation_started else "lookup",
            },
            now=context.clock().timestamp(),
        )
        if creation_started:
            campaign_operations.mark_uncertain(context.database, task.id, receipt["call_id"])
        raise
    tasks.complete_step(context.database, task, receipt["call_id"], json.dumps(result))
    status = campaign_operations.finish(
        context.database, receipt["operation_id"], result, now=context.clock().timestamp()
    )
    if status == "uncertain":
        campaign_operations.mark_uncertain(context.database, task.id, receipt["call_id"])
    return displayed({**receipt, "status": status, "result": result, "page": page}, context)


async def _reuse(
    receipt: JsonObject, fields: dict[str, str], reach: Reach, context: ToolContext
) -> JsonObject:
    if context.decision.authority_guard:
        context.decision.authority_guard()
    if receipt["status"] == "started" and campaign_crm.contact_in_flight(
        context.database, receipt["operation_id"], now=context.clock().timestamp()
    ):
        return displayed(receipt, context)
    if receipt["status"] in {"failed", "uncertain", "started"}:
        try:
            observed = await crm_contacts.search(reach, fields["email"])
        except (ProviderError, httpx.HTTPError, ValueError) as error:
            return displayed({**receipt, "reconciliation_error": str(error)}, context)

        if observed is None:
            return displayed(receipt, context)
        if not isinstance(observed.record, CrmPerson) or fields["email"].casefold() not in {
            email.casefold() for email in observed.record.emails
        }:
            raise ValueError(
                "CRM identity changed during reconciliation; preserve the uncertain receipt."
            )
        result = {
            "word": observed.word,
            "crm_id": observed.record.id,
            "created": False,
            "contact": asdict(observed.record),
        }
        if not campaign_crm.reconcile_contact(
            context.database, receipt["operation_id"], result, now=context.clock().timestamp()
        ):
            return displayed(receipt, context)
        receipt = {**receipt, "status": "completed", "result": result}
    if receipt["status"] != "completed":
        return displayed(receipt, context)
    result = receipt["result"]
    record = await crm_changes.record_now(reach, result["word"], result["crm_id"])
    if not isinstance(record.record, CrmPerson) or fields["email"].casefold() not in {
        email.casefold() for email in record.record.emails
    }:
        raise ValueError("The cached CRM contact changed identity; reconcile before logging.")
    return {**receipt, "page": _link(record.record, record.word, fields["email"], reach, context)}


async def _authorize(
    campaign: Campaign, fields: dict[str, str], reach: Reach, context: ToolContext
) -> None:
    if (
        context.run_state.task
        and tasks.root(context.database, context.run_state.task).trigger == "compose"
    ):
        raise ValueError(
            "Not run: a campaign's CRM contacts can't be added from Compose. Nothing was added."
            " Tell the user they can ask for it in Atlas's chat, as part of the campaign."
        )
    if (
        context.decision.authorize is None
        or await context.decision.authorize(
            "stacked_sales_action",
            {
                "kind": "crm.change",
                "connection_id": reach.connection.id,
                "account": reach.account,
                "effect": {
                    "action": "create missing campaign contact",
                    "campaign_id": campaign.id,
                    "fields": fields,
                },
            },
            context,
        )
        is not False
    ):
        raise ValueError("Creating this CRM contact is not covered by the current requested scope.")


def _link(record: object, word: str, address: str, reach: Reach, context: ToolContext) -> str:
    if not isinstance(record, CrmPerson):
        raise ValueError("Use an actual CRM person record.")
    if address.casefold() in rep_addresses(context.database):
        raise ValueError("The user is not an outreach contact.")
    crm = {
        "account": crm_account(reach.connection),
        "record": f"{word}:{record.id}",
        "owner": "user" if record.rep_owns else "teammate",
    }
    where = f"{PROVIDER_NAMES.get(reach.connection.provider, '')} {word} {record.id}".strip()
    try:
        return crm_person(
            address,
            name=record.name,
            crm=crm,
            why=f"{where}: a campaign's contact",
            today=edit_day(context.clock().timestamp()),
        )
    except Refused as refused:
        raise ValueError(f"The contact's Rolodex page wasn't linked: {refused}") from refused
