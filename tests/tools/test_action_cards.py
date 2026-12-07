"""Every tool whose write the user reviews on a `tool.action` card declares how that card reads,
drawn from the exact stored call."""

import ast
import sqlite3
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from atlas.api.card_views import card_view, cards_viewed
from atlas.api.contracts.approval_actions import ActionLine, BrowserSend, ToolAction
from atlas.api.contracts.approvals import ApprovalCard
from atlas.store import approvals, custom_mcp
from atlas.store.approvals import Card
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.tools import action_cards, registry

_TOOLS = Path(registry.__file__).parent
_OWN_CARDS = frozenset({"MacWriteNotes", "ClickElement"})


def _called(function: ast.AST) -> set[str]:
    return {
        name
        for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and (name := getattr(node.func, "id", getattr(node.func, "attr", None)))
    }


def _reaching_review() -> set[str]:
    reaching: set[str] = set()
    for module in _TOOLS.glob("*.py"):
        source = module.read_text()
        if "from atlas.tools.action_review import propose" not in source:
            continue
        tree = ast.parse(source)
        calls = {
            node.name: _called(node)
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", None) == "register"
                and len(node.args) >= 3
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[2], ast.Name)
            ):
                continue
            seen, todo = set[str](), [node.args[2].id]
            while todo:
                if (function := todo.pop()) in seen:
                    continue
                seen.add(function)
                todo.extend(calls.get(function, set()))
            if "propose" in seen:
                reaching.add(str(node.args[0].value))
    return reaching


def _no_tool(args: dict[str, Any], _context: registry.ToolContext) -> str:
    return "{}"


def test_a_write_reviewed_on_a_card_that_says_not_how_it_reads_never_registers() -> None:
    with pytest.raises(ValueError, match="declares no card"):
        registry.register(
            "EditTestRecord",
            {"description": "", "parameters": {"type": "object"}},
            _no_tool,
            namespace="apps",
            step=("update", "a test record"),
            effects=registry.Effects(review="card"),
        )
    assert registry.declaration("EditTestRecord") is None


def test_every_other_tool_reaching_a_tool_action_card_declares_how_it_reads() -> None:
    mixed = registry.tools_where(lambda tool: tool.effects.review == "mixed")
    reviewed = (mixed | _reaching_review()) - _OWN_CARDS
    assert {"RunAppAction", "PublishGitHubBranch", "CreateInstantlyCampaign", "Shell"} <= reviewed
    assert reviewed <= registry.registered_names()

    undeclared = sorted(
        name
        for name in reviewed - set(action_cards.RAW_REQUESTS)
        if registry.action_card(name) is None
    )

    assert undeclared == []
    assert all(registry.action_card(name) is None for name in action_cards.RAW_REQUESTS)


def _card(tool: str, arguments: dict[str, Any], target: dict[str, Any] | None = None) -> Card:
    return Card(
        id="card-1",
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=None,
        account="Northwind",
        kind="tool.action",
        payload={
            "tool": tool,
            "arguments": arguments,
            "evidence": None,
            "device_id": None,
            "context": target,
        },
        proposed_payload=None,
        summary="The summary",
        status="pending",
        problem=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=1_791_558_000.0,
        decided_at=None,
    )


def _lines(view: ApprovalCard) -> list[tuple[str, str, str | None]]:
    assert view.tool_action is not None
    return [(line.label, line.value, line.before) for line in view.tool_action.lines]


def test_a_linear_comment_says_where_it_goes_and_what_it_says() -> None:
    view = card_view(
        _card(
            "CreateLinearComment",
            {
                "connection": "conn-1",
                "request_id": "r-1",
                "fields": {"issueId": "ENG-412", "body": "Customer wants Friday"},
            },
        )
    )

    assert view.tool_action is not None and view.tool_action.app == "Linear"
    assert view.heading == "Allow Atlas to comment on ENG-412 in Linear?"
    assert view.yes_word == "Allow"
    assert _lines(view) == [("Issue", "ENG-412", None), ("Comment", "Customer wants Friday", None)]
    assert view.request is None


def test_a_heading_never_names_an_id_the_rep_cant_read() -> None:
    view = card_view(
        _card(
            "EditLinearIssue",
            {
                "connection": "conn-1",
                "request_id": "r-1",
                "id": "6f1c3a2e-8b9d-4c1e-9a7b-2d3e4f5a6b7c",
                "fields": {"title": "Fix the login page"},
            },
        )
    )

    assert view.heading == "Allow Atlas to update a Linear issue?"
    assert view.yes_word == "Allow"
    assert ("Title", "Fix the login page", None) in _lines(view)


def test_ids_read_as_the_names_the_work_read_them_by_and_the_call_stays_exact() -> None:
    issue, team = "6f1c3a2e-8b9d-4c1e-9a7b-2d3e4f5a6b7c", "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"
    card = _card(
        "EditLinearIssue",
        {
            "connection": "conn-1",
            "request_id": "r-1",
            "id": issue,
            "fields": {"title": "Fix the login page", "teamId": team},
        },
    )
    card.payload["names"] = {issue: "ENG-412", team: "Engineering"}
    view = card_view(card)

    assert view.heading == "Allow Atlas to update ENG-412 in Linear?"
    assert ("Issue", "ENG-412", None) in _lines(view)
    assert ("Team", "Engineering", None) in _lines(view)
    assert card.payload["arguments"]["fields"]["teamId"] == team


def test_a_notion_page_reads_by_its_title() -> None:
    card = _card(
        "AppendNotionPage",
        {"connection": "conn-1", "page_id": "8c1f0e2d3b4a59687766554433221100", "markdown": "Hi"},
    )
    card.payload["names"] = {"8c1f0e2d3b4a59687766554433221100": "Acme account plan"}
    assert ("Page", "Acme account plan", None) in _lines(card_view(card))


def test_a_notion_edit_shows_the_words_before_and_after() -> None:
    view = card_view(
        _card(
            "EditNotionPage",
            {
                "connection": "conn-1",
                "page_id": "page-1",
                "old_text": "Pilot starts in May",
                "new_text": "Pilot starts in June",
            },
        )
    )

    assert view.tool_action is not None and view.tool_action.app == "Notion"
    assert view.yes_word == "Allow"
    assert ("Text", "Pilot starts in June", "Pilot starts in May") in _lines(view)


def test_an_apps_table_change_reads_from_the_actions_own_words() -> None:
    view = card_view(
        _card(
            "RunAppAction",
            {
                "app": "attio",
                "action": "update-record",
                "connection": "conn-1",
                "arguments": {"record_id": "rec_81", "values": {"job_title": "VP Sales"}},
            },
        )
    )

    assert view.tool_action is not None and view.tool_action.app == "Attio"
    assert view.heading == "Allow Atlas to update record in Attio?"
    assert view.yes_word == "Allow"
    assert _lines(view) == [("Record id", "rec_81", None), ("Job title", "VP Sales", None)]


def test_an_apps_table_action_named_noun_first_still_leads_with_its_verb() -> None:
    view = card_view(
        _card(
            "RunAppAction",
            {"app": "Close", "action": "lead_delete", "arguments": {"lead_id": "lead_1"}},
        )
    )

    assert view.yes_word == "Allow"
    assert view.heading == "Allow Atlas to delete lead in Close?"


_CREATE_CONTACT = (
    "crm_contacts__post-/crm/objects/2026-09/contacts_/crm/objects/2026-09-beta/{objectType}"
)
_LINK_CONTACT = (
    "crm_contacts__put-/crm/objects/2026-09/{fromObjectType}/{fromObjectId}/associations/default/"
    "{toObjectType}/{toObjectId}_/crm/objects/2026-09-beta/{fromObjectType}/{fromObjectId}/"
    "associations/default/{toObjectType}/{toObjectId}"
)
_CREATE_DEAL = "crm_deals__post-/crm/objects/2026-09/0-3_/crm/objects/2026-09-beta/{objectType}"


def _hubspot(action: str, described: str | None) -> ApprovalCard:
    tool = {"server": "HubSpot", "name": action, "description": described}
    kept = None if described is None else {"app_tool": tool}
    return card_view(
        _card(
            "RunAppAction",
            {
                "app": "hubspot",
                "action": action,
                "connection": "conn-1",
                "arguments": {"properties": {"email": "buyer@paper-kite.example"}},
            },
            kept,
        )
    )


@pytest.mark.parametrize(
    ("action", "described", "heading"),
    [
        (
            _CREATE_CONTACT,
            "Create a contact",
            "Allow Atlas to add buyer@paper-kite.example to HubSpot?",
        ),
        (_LINK_CONTACT, "Create Association", "Allow Atlas to create an association in HubSpot?"),
        (_CREATE_DEAL, "Create", "Allow Atlas to create a deal in HubSpot?"),
        (_CREATE_DEAL, "GDPR Delete", "Allow Atlas to GDPR delete in HubSpot?"),
        (_CREATE_CONTACT, None, "Allow Atlas to add buyer@paper-kite.example to HubSpot?"),
        (_CREATE_DEAL, None, "Allow Atlas to make changes in HubSpot?"),
    ],
)
def test_an_app_action_named_by_its_api_path_reads_from_its_own_description(
    action: str, described: str | None, heading: str
) -> None:
    view = _hubspot(action, described)

    assert view.tool_action is not None and view.tool_action.app == "HubSpot"
    assert view.heading == heading
    assert view.row_title is not None and "/" not in view.row_title, view.row_title
    assert "crm" not in view.row_title.lower()


def test_an_app_action_named_by_its_api_path_titles_its_row_by_its_description() -> None:
    assert _hubspot(_CREATE_DEAL, "Create").row_title == "Create a deal in HubSpot"
    assert (
        _hubspot(_CREATE_CONTACT, "Create a contact").row_title
        == "Add buyer@paper-kite.example to HubSpot"
    )


@pytest.mark.parametrize(
    ("names", "linked_to"),
    [
        ({"210001": "Paper Kite", "210002": "Paper Kite pilot"}, "Paper Kite and Paper Kite pilot"),
        ({"210001": "Paper Kite"}, "Paper Kite and 1 unnamed record"),
        ({}, "2 unnamed records"),
    ],
)
def test_a_hubspot_contact_card_names_the_contact_and_links_without_changing_the_call(
    names: dict[str, str], linked_to: str
) -> None:
    card = _card(
        "RunAppAction",
        {
            "app": "hubspot",
            "action": _CREATE_CONTACT,
            "connection": "conn-1",
            "arguments": {
                "properties": {
                    "firstname": "Avery",
                    "lastname": "Quill",
                    "email": "avery.quill@paper-kite.example",
                    "jobtitle": "Test systems lead",
                },
                "associations": [
                    {
                        "to": {"id": "210001"},
                        "types": [
                            {"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 279}
                        ],
                    },
                    {
                        "to": {"id": "210002"},
                        "types": [
                            {"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 4}
                        ],
                    },
                ],
            },
        },
        {
            "app_tool": {
                "server": "HubSpot",
                "name": _CREATE_CONTACT,
                "description": "Create a contact",
            }
        },
    )
    card.payload["names"] = names
    original = deepcopy(card.payload)

    view = card_view(card)

    assert (
        view.heading
        == "Allow Atlas to add Avery Quill (avery.quill@paper-kite.example) to HubSpot?"
    )
    assert view.row_title.startswith("Add Avery Quill")
    assert _lines(view) == [
        ("First name", "Avery", None),
        ("Last name", "Quill", None),
        ("Email", "avery.quill@paper-kite.example", None),
        ("Job title", "Test systems lead", None),
        ("Linked to", linked_to, None),
    ]
    assert (view.status, view.yes_word, view.no_word) == ("pending", "Allow", "Deny")
    assert card.payload == original


def _custom_action(database: sqlite3.Connection, connection_id: str) -> Card:
    create_session(database, "session-1", source="chat", model="gpt-6-luna", now=0)
    return approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=None,
        account=connection_id,
        kind="tool.action",
        payload={
            "tool": "RunAppAction",
            "arguments": {
                "app": "custom_mcp",
                "connection": connection_id,
                "action": "find_contact",
                "arguments": {"email": "dana@acme.com"},
            },
            "evidence": None,
            "device_id": None,
            "context": None,
        },
        summary="Find Dana",
        now=0,
    )


def test_a_custom_connections_card_with_no_target_names_the_connection_as_the_user_does() -> None:
    with closing(connect()) as database:
        saved = custom_mcp.save(
            database,
            name="Company CRM",
            url="https://crm.example/mcp",
            auth="oauth",
            tools=[],
            now=1,
        )

        [view] = cards_viewed(database, [_custom_action(database, saved.id)], now=2)

    assert view.tool_action is not None and view.tool_action.app == "Company CRM"
    assert view.heading == "Allow Atlas to run find contact in Company CRM?"
    assert "custom_mcp" not in (view.row_title or "")


def test_a_custom_connections_card_whose_connection_is_gone_never_names_its_raw_kind() -> None:
    with closing(connect()) as database:
        [view] = cards_viewed(database, [_custom_action(database, "conn-gone")], now=2)

    assert view.tool_action is not None and view.tool_action.app == "Custom MCP"
    assert view.heading == "Allow Atlas to run find contact in Custom MCP?"


def test_a_github_publish_shows_what_changes_never_the_snapshot() -> None:
    view = card_view(
        _card(
            "PublishGitHubBranch",
            {
                "checkout_id": "c-1",
                "message": "Fix the login copy",
                "title": "Login copy",
                "body": "Tested.",
                "_snapshot": {"entries": [{"path": "README.md", "content": "c2VjcmV0"}]},
                "_publishes": {
                    "repository": "acme/private",
                    "branch": "atlas/task-1",
                    "files": [
                        {"path": "README.md", "change": "changed"},
                        {"path": "src/new.py", "change": "added"},
                    ],
                },
            },
        )
    )

    assert view.heading == "Allow Atlas to publish changes to acme/private in GitHub?"
    assert view.yes_word == "Allow"
    lines = _lines(view)
    assert ("Files", "README.md (changed)\nsrc/new.py (added)", None) in lines
    assert ("Branch", "atlas/task-1", None) in lines
    assert "c2VjcmV0" not in str(view.model_dump())


def test_a_mac_file_rename_shows_the_name_before_and_after() -> None:
    view = card_view(
        _card(
            "EditMacFiles",
            {"action": "rename", "path": "~/Downloads/q3.pdf", "name": "Q3 plan.pdf"},
        )
    )

    assert view.yes_word == "Allow"
    assert ("Name", "Q3 plan.pdf", "~/Downloads/q3.pdf") in _lines(view)


def test_a_file_named_in_the_file_shape_says_where_it_comes_from_never_its_json() -> None:
    sent = card_view(
        _card(
            "UploadFile",
            {"from": {"message_file_id": "mf-1"}, "name": "Q3 plan.pdf", "account": "a@b.com"},
        )
    )
    on_the_computer = card_view(
        _card(
            "CopyFromCloudComputer",
            {"from": {"path": "work/q3.pdf"}, "computer_path": "~/Downloads/q3.pdf"},
        )
    )
    before_the_shape = card_view(_card("UploadFile", {"path": "work/q3.pdf"}))

    assert sent.heading == "Allow Atlas to save Q3 plan.pdf to your drive?"
    assert ("File", "A file you sent", None) in _lines(sent)
    assert ("From", "work/q3.pdf", None) in _lines(on_the_computer)
    assert ("File", "work/q3.pdf", None) in _lines(before_the_shape)
    assert "mf-1" not in str(_lines(sent))


def test_a_raw_google_request_in_a_task_keeps_its_exact_request_and_runs() -> None:
    view = card_view(
        _card(
            "RunGoogleMethod",
            {
                "method": "tasks.tasks.insert",
                "parameters": {"tasklist": "@default"},
                "body": {"title": "Call Priya"},
                "account": "dana@northwind.io",
            },
        )
    )

    assert view.yes_word == "Allow"
    assert view.tool_action is None
    assert view.request is not None and view.request.method_id == "tasks.tasks.insert"
    assert view.request.app == "Google"
    assert '"title": "Call Priya"' in view.request.body


def test_a_card_whose_tool_is_gone_still_shows_every_argument() -> None:
    view = card_view(_card("retired_write", {"title": "Old"}))

    assert view.tool_action is not None
    assert view.tool_action.lines == [ActionLine(label="Title", value="Old")]
    assert view.yes_word == "Allow"


def test_a_card_whose_tool_is_gone_is_named_by_the_app_its_tool_reached() -> None:
    gone = card_view(_card("linear_retired_write", {"title": "Old"}))
    unknown = card_view(_card("retired_write", {"title": "Old"}))

    assert gone.tool_action is not None and gone.tool_action.app == "Linear"
    assert unknown.tool_action is not None and unknown.tool_action.app == "Retired"


def test_a_command_or_coding_job_card_names_the_computer_it_runs_on() -> None:
    on_the_mac = card_view(
        _card("CodingAgent", {"action": "launch", "where": "mac", "prompt": "Build a tool"})
    )
    on_the_cloud = card_view(_card("CodingAgent", {"action": "launch", "prompt": "Build a tool"}))
    sent_more = card_view(_card("CodingAgent", {"action": "reply", "prompt": "Add a flag"}))
    with_a_file = card_view(
        _card(
            "CodingAgent",
            {"action": "launch", "prompt": "Use it", "files": [{"message_file_id": "mf-1"}]},
        )
    )
    mac_command = card_view(_card("Shell", {"command": "ls", "machineId": "mac-1"}))
    cloud_command = card_view(_card("Shell", {"command": "ls"}))

    assert on_the_mac.tool_action is not None and on_the_mac.tool_action.app == "Mac"
    assert on_the_mac.heading == "Allow Atlas to start a coding job on your Mac?"
    assert on_the_cloud.heading == "Allow Atlas to start a coding job on your cloud computer?"
    assert sent_more.heading == "Allow Atlas to send a coding job more work?"
    assert ("Files", "A file you sent", None) in _lines(with_a_file)
    assert "mf-1" not in str(_lines(with_a_file))
    assert mac_command.tool_action is not None and mac_command.tool_action.app == "Mac"
    assert mac_command.heading == "Allow Atlas to run a command on your Mac?"
    assert cloud_command.heading == "Allow Atlas to run a command on your cloud computer?"


def test_a_coding_job_or_command_card_held_for_a_linux_computer_names_it_so() -> None:
    launch = {"action": "launch", "where": "mac", "prompt": "Build a tool"}

    on_linux = card_view(_card("CodingAgent", launch, {"platform": "linux"}))
    command = card_view(_card("RunComputerCommand", {"command": "ls"}, {"platform": "linux"}))

    assert on_linux.tool_action is not None and on_linux.tool_action.app == "Computer"
    assert on_linux.heading == "Allow Atlas to start a coding job on your computer?"
    assert command.tool_action is not None and command.tool_action.app == "Computer"
    assert command.heading == "Allow Atlas to run a command on your computer?"


def test_a_website_send_is_always_named_by_its_site() -> None:
    with pytest.raises(ValidationError, match="site"):
        BrowserSend(url="https://x.com/compose", site="", title="Post", button="Post", fields=[])
    with pytest.raises(ValidationError, match="app"):
        ToolAction(app="", lines=[])
