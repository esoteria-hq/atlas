"""Lenient argument repair for app connection labels, Task verification_criteria lists, and
Salesforce SOSL search / read-only CRM objects."""

import asyncio
import json
import uuid
from collections.abc import Sequence
from contextlib import closing
from typing import Any

import httpx
import pytest

from atlas.connections.reach import NotConnected
from atlas.crm_account import CrmAccount
from atlas.harness.delegation import Delegations
from atlas.harness.prompt import Trigger
from atlas.integrations import hubspot, salesforce
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.sales_catalogue import operations
from atlas.integrations.sales_requests import send
from atlas.memory.store import MemoryStore
from atlas.pictures import Picture
from atlas.sales_apps import native_app
from atlas.sales_arguments import check_arguments
from atlas.sales_policy import operation_runs
from atlas.store import sessions, tasks
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.tools.app_connections import app_connection
from atlas.tools.registry import SubagentType, ToolContext
from atlas.tools.tool_context import CatalogContext, RunContext, ServiceContext


def _crm_context(database_connections: list[tuple[str, str, CrmAccount]]) -> ToolContext:
    database = connect()
    for index, (provider, address, crm) in enumerate(database_connections, start=1):
        save_connection(
            database,
            provider=provider,
            address=address,
            name=address,
            scopes=(),
            now=float(index),
            key=f"{crm.id}:{address.lower()}",
            crm=crm,
        )
    providers = Providers(
        Provider(salesforce.salesforce_app("sf-id", "sf-secret"), httpx.AsyncClient()),
        Provider(hubspot.hubspot_app("hs-id", "hs-secret"), httpx.AsyncClient()),
    )
    return ToolContext(
        "arg-repair",
        MemoryStore(),
        database,
        services=ServiceContext(providers=providers),
        run_state=RunContext(trigger="chat"),
    )


def _invoke_task(args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    now = 1_000.0
    prompts: list[str] = []
    with closing(connect()) as database:
        parent_session = uuid.uuid4().hex
        sessions.create_session(database, parent_session, source="chat", model="gpt-test", now=now)
        msg_id = sessions.add_message(
            database, parent_session, sessions.Message("user", "Run check"), now=now
        )
        parent = tasks.begin(
            database,
            session_id=parent_session,
            message_id=msg_id,
            instruction="Run check",
            trigger="chat",
            toolset="chat",
            owner="owner-1",
            now=now,
        )

        def fake_start(
            session_id: str,
            text: str,
            *,
            trigger: Trigger,
            toolset: str,
            instructions: str,
            model_text: str | None = None,
            parent_id: str,
            delegation_key: str,
            allowed_tools: frozenset[str],
            subagent_type: SubagentType,
            description: str,
            readonly: bool,
            pictures: Sequence[Picture],
        ) -> None:
            del trigger, instructions, model_text, allowed_tools, pictures
            prompts.append(text)
            sessions.create_session(database, session_id, source="chat", model="gpt-test", now=now)
            child_msg = sessions.add_message(
                database, session_id, sessions.Message("user", text), now=now
            )
            tasks.begin(
                database,
                session_id=session_id,
                message_id=child_msg,
                instruction=text,
                trigger="job",
                toolset=toolset,
                owner="owner-1",
                parent_id=parent_id,
                delegation_key=delegation_key,
                subagent_type=subagent_type,
                description=description,
                readonly=readonly,
                now=now,
            )

        delegations = Delegations(
            database,
            start=fake_start,
            now=lambda: now,
            stop=lambda _id: None,
            steer=lambda _id, _msg: None,
        )
        context = ToolContext(
            session_id=parent.session_id,
            memory=MemoryStore(),
            database=database,
            catalog=CatalogContext(offered=frozenset()),
            run_state=RunContext(task=parent, tool_call_id="call-1"),
        )
        result = json.loads(asyncio.run(delegations.invoke("Task", args, context)))
    return result, prompts


@pytest.mark.parametrize(
    ("provider", "address", "org_name", "passed_label"),
    [
        ("salesforce", "me", "Northwind", "me in Salesforce (Northwind)"),
        (
            "salesforce",
            "agent@company.example.com",
            "Northwind",
            "agent@company.example.com in Salesforce (Northwind)",
        ),
        ("hubspot", "me", "northwind.io", "me in HubSpot (northwind.io)"),
        ("salesforce", "me", "Northwind", "ME in salesforce (northwind)"),
        ("hubspot", "me", "northwind.io", "me in HubSpot"),
    ],
)
def test_app_connection_accepts_atlas_display_labels(
    provider: str, address: str, org_name: str, passed_label: str
) -> None:
    app = native_app(provider)
    assert app is not None
    crm = CrmAccount(
        id="org-1", name=org_name, address="https://northwind.my.salesforce.com", user="u1"
    )
    context = _crm_context([(provider, address, crm)])
    with closing(context.database):
        reach = app_connection(context, app, passed_label)
        assert reach.connection.provider == provider
        assert reach.connection.address == address


def test_app_connection_disambiguates_multiple_orgs_by_display_label_and_rejects_wrong_org() -> (
    None
):
    app = native_app("salesforce")
    assert app is not None
    northwind = CrmAccount(
        id="org-1", name="Northwind", address="https://northwind.my.salesforce.com", user="u1"
    )
    acme = CrmAccount(id="org-2", name="Acme", address="https://acme.my.salesforce.com", user="u2")
    context = _crm_context([("salesforce", "me", northwind), ("salesforce", "me", acme)])
    with closing(context.database):
        chosen = app_connection(context, app, "me in Salesforce (Northwind)")
        assert chosen.crm is not None
        assert chosen.crm.name == "Northwind"
        with pytest.raises(NotConnected, match="Several Salesforce connections"):
            app_connection(context, app, "me in Salesforce")
        with pytest.raises(NotConnected, match="isn't connected at Salesforce"):
            app_connection(context, app, "me in Salesforce (OtherOrg)")


def test_delegation_coerces_verification_criteria_list_of_strings() -> None:
    result, prompts = _invoke_task(
        {
            "subagent_type": "executor",
            "description": "Audit expenses",
            "prompt": "Check all submitted expenses.",
            "verification_criteria": [
                "  Quote the expense policy source.  ",
                "",
                "   ",
                "Report total reimbursement amount.",
            ],
        }
    )
    assert "error" not in result
    assert len(prompts) == 1
    assert (
        "<verification_criteria>\n"
        "Quote the expense policy source.\n"
        "Report total reimbursement amount.\n"
        "</verification_criteria>"
    ) in prompts[0]


def test_delegation_accepts_blank_or_clone_verification_criteria_list_and_rejects_non_strings() -> (
    None
):
    blank, blank_prompts = _invoke_task(
        {
            "subagent_type": "executor",
            "description": "Blank list",
            "prompt": "Check Acme.",
            "verification_criteria": ["   ", "\t"],
        }
    )
    assert "error" not in blank
    assert "<verification_criteria>" not in blank_prompts[0]

    clone, clone_prompts = _invoke_task(
        {
            "subagent_type": "clone",
            "description": "Clone list",
            "prompt": "Check Acme.",
            "verification_criteria": ["check 1"],
        }
    )
    assert "error" not in clone
    assert "<verification_criteria>" not in clone_prompts[0]

    for bad in (123, {"a": 1}, True, ["check 1", 123]):
        refused, prompts = _invoke_task(
            {
                "subagent_type": "executor",
                "description": "Bad criteria",
                "prompt": "Check Acme.",
                "verification_criteria": bad,
            }
        )
        assert "verification_criteria must be one string" in refused["error"]
        assert prompts == []


@pytest.mark.parametrize(
    "query",
    [
        (
            "FIND {GrowthCorp} IN ALL FIELDS RETURNING Account(Id, Name), "
            "Opportunity(Id, Name), Revenue_Adjustment__c"
        ),
        "FIND {Acme} RETURNING Account, Contact",
        (
            "FIND {Meridian Corp} IN ALL FIELDS RETURNING Opportunity(Id, Name), "
            "Account(Id, Name), Case(Id, CaseNumber, Subject)"
        ),
        "FIND {Meridian} IN ALL FIELDS RETURNING Case(Id, CaseNumber, Subject, Status)",
    ],
)
def test_salesforce_sosl_search_allows_bare_returning_objects_and_crm_cases(query: str) -> None:
    check_arguments("salesforce", "search", {"parameters": {"q": query}})


@pytest.mark.parametrize(
    ("method", "path", "expected"),
    [
        ("GET", "/services/data/v67.0/search?q=FIND+{Acme}+RETURNING+Account", "reads"),
        ("GET", "/services/data/v67.0/sobjects/Case/describe", "reads"),
        ("PATCH", "/services/data/v67.0/sobjects/Case/5001", "changes"),
        ("DELETE", "/services/data/v67.0/sobjects/Case/5001", "never"),
        ("GET", "/services/data/v67.0/sobjects/Contract/describe", "reads"),
        ("DELETE", "/services/data/v67.0/sobjects/Contract/8001", "never"),
        ("GET", "/services/data/v67.0/sobjects/OpportunityStage", "reads"),
        ("PATCH", "/services/data/v67.0/sobjects/OpportunityStage/1", "never"),
        ("GET", "/services/data/v67.0/sobjects/AccountTeamMember", "reads"),
        ("PATCH", "/services/data/v67.0/sobjects/AccountTeamMember/1", "never"),
        ("GET", "/services/data/v67.0/sobjects/CampaignMemberStatus/describe", "reads"),
        ("PATCH", "/services/data/v67.0/sobjects/CampaignMemberStatus/1", "never"),
        ("GET", "/services/data/v67.0/sobjects/Attachment", "reads"),
        ("PATCH", "/services/data/v67.0/sobjects/Attachment/1", "never"),
        ("GET", "/services/data/v67.0/sobjects/PermissionSet", "never"),
        ("GET", "/services/data/v67.0/sobjects/ApexClass", "never"),
    ],
)
def test_salesforce_policy_allows_crm_objects_and_keeps_admin_exclusions(
    method: str, path: str, expected: str
) -> None:
    assert operation_runs("salesforce", "search", method=method, path=path) == expected


@pytest.mark.anyio
async def test_salesforce_search_send_allows_bare_objects_and_still_rejects_excluded_objects() -> (
    None
):
    sent: list[httpx.Request] = []
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: sent.append(request) or httpx.Response(200, json={"searchRecords": []})
        )
    ) as http:
        await send(
            http,
            "salesforce",
            "https://acme.my.salesforce.com",
            "key",
            operations("salesforce")["search"],
            {
                "parameters": {
                    "q": (
                        "FIND {GrowthCorp} IN ALL FIELDS RETURNING Account(Id, Name), "
                        "Case(Id, Subject), Revenue_Adjustment__c"
                    )
                }
            },
        )
        assert len(sent) == 1
        with pytest.raises(ProviderError, match="sales access"):
            await send(
                http,
                "salesforce",
                "https://acme.my.salesforce.com",
                "key",
                operations("salesforce")["search"],
                {"parameters": {"q": "FIND {Acme} RETURNING Account, PermissionSet"}},
            )
